from __future__ import annotations

import csv
import html
import json
import math
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from .db import session_scope, upgrade_database
from .embeddings import unpack_vector
from .models import (
    Candidate,
    CandidateSource,
    Embedding,
    LibraryItem,
    Recommendation,
    RecommendationEvidence,
    RecommendationRun,
    UserFeedback,
)
from .providers.ollama import OllamaClient, OllamaError
from .settings import Settings


@dataclass(slots=True)
class RecommendationStats:
    candidates_examined: int = 0
    candidates_scored: int = 0
    llm_calls: int = 0
    llm_failures: int = 0
    recommendations_saved: int = 0
    run_id: int | None = None


def _json_list(raw: str) -> list[str]:
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        return []
    return [str(item) for item in value] if isinstance(value, list) else []


def _quality_score(candidate: Candidate) -> float:
    rating = max(0.0, min(10.0, candidate.vote_average or 0.0)) / 10.0
    confidence = min(1.0, math.log10(max(candidate.vote_count, 0) + 1) / 4.5)
    return rating * (0.35 + 0.65 * confidence)


def _evidence_reason(candidate: Candidate, item: LibraryItem, similarity: float) -> str:
    candidate_genres = {name.casefold() for name in _json_list(candidate.genres_json)}
    item_genres = {genre.name.casefold(): genre.name for genre in item.genres}
    shared = [item_genres[key] for key in candidate_genres & item_genres.keys()]
    parts = [f"semantic similarity {similarity:.3f}"]
    if shared:
        parts.append("shared genres: " + ", ".join(sorted(shared)[:4]))
    if candidate.year and item.year and abs(candidate.year - item.year) <= 5:
        parts.append("similar era")
    return "; ".join(parts)


def _llm_schema(candidate_id: int, evidence_ids: list[int]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "candidate_id": {"type": "integer", "enum": [candidate_id]},
            "compatibility_score": {
                "type": "integer",
                "minimum": 0,
                "maximum": 100,
            },
            "confidence": {
                "type": "string",
                "enum": ["low", "medium", "high"],
            },
            "because_you_own_ids": {
                "type": "array",
                "items": {"type": "integer", "enum": evidence_ids},
                "minItems": 1 if evidence_ids else 0,
                "maxItems": len(evidence_ids),
                "uniqueItems": True,
            },
            "strengths": {
                "type": "array",
                "items": {"type": "string"},
                "maxItems": 5,
            },
            "concerns": {
                "type": "array",
                "items": {"type": "string"},
                "maxItems": 3,
            },
            "explanation": {"type": "string"},
        },
        "required": [
            "candidate_id",
            "compatibility_score",
            "confidence",
            "because_you_own_ids",
            "strengths",
            "concerns",
            "explanation",
        ],
        "additionalProperties": False,
    }


def _llm_messages(
    candidate: Candidate,
    deterministic_score: float,
    evidence: list[tuple[LibraryItem, float]],
) -> list[dict[str, str]]:
    candidate_payload = {
        "id": candidate.id,
        "title": candidate.title,
        "year": candidate.year,
        "overview": candidate.overview,
        "genres": _json_list(candidate.genres_json),
        "keywords": _json_list(candidate.keywords_json),
        "directors": _json_list(candidate.directors_json),
        "principal_cast": _json_list(candidate.actors_json)[:12],
        "tmdb_vote_average": candidate.vote_average,
        "tmdb_vote_count": candidate.vote_count,
        "deterministic_score": round(deterministic_score, 2),
    }
    owned_payload = [
        {
            "id": item.id,
            "title": item.title,
            "year": item.year,
            "genres": [genre.name for genre in item.genres],
            "summary": item.summary[:700],
            "semantic_similarity": round(similarity, 4),
        }
        for item, similarity in evidence
    ]
    return [
        {
            "role": "system",
            "content": (
                "You are the constrained recommendation-reranking component of Plex "
                "Librarian. Use only the supplied candidate and verified owned titles. "
                "Do not invent ownership, ratings, people, titles, or facts. The database "
                "has already verified that the candidate is not owned. Evaluate taste fit, "
                "not general popularity. Return only the required structured object."
            ),
        },
        {
            "role": "user",
            "content": json.dumps(
                {"candidate": candidate_payload, "verified_owned_evidence": owned_payload},
                ensure_ascii=False,
            ),
        },
    ]


def _write_outputs(
    output_dir: Path,
    run: RecommendationRun,
    rows: list[dict[str, Any]],
) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    csv_path = output_dir / "recommendations_dynamic.csv"
    fields = [
        "rank",
        "final_score",
        "deterministic_score",
        "llm_score",
        "confidence",
        "title",
        "year",
        "tmdb_id",
        "imdb_id",
        "genres",
        "because_you_own",
        "explanation",
        "strengths",
        "concerns",
    ]
    with csv_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)

    payload = {
        "run_id": run.id,
        "generated_at": (run.completed_at or datetime.now(timezone.utc)).isoformat(),
        "provider": run.provider,
        "model": run.model,
        "recommendations": rows,
    }
    (output_dir / "recommendations_dynamic.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    cards: list[str] = []
    for row in rows:
        evidence = "".join(
            f"<li>{html.escape(value)}</li>"
            for value in str(row["because_you_own"]).split(" | ")
            if value
        )
        strengths = "".join(
            f"<li>{html.escape(value)}</li>" for value in row["strengths_list"]
        )
        concerns = "".join(
            f"<li>{html.escape(value)}</li>" for value in row["concerns_list"]
        )
        cards.append(
            f"""
            <article class="card">
              <div class="score">{row['final_score']:.1f}</div>
              <h2>{html.escape(row['title'])} <small>({row['year'] or '—'})</small></h2>
              <p class="meta">Confidence: {html.escape(row['confidence'])} · TMDb votes: {row['vote_count']}</p>
              <p>{html.escape(row['explanation'])}</p>
              <h3>Because you own</h3><ul>{evidence}</ul>
              <h3>Strengths</h3><ul>{strengths}</ul>
              {f'<h3>Considerations</h3><ul>{concerns}</ul>' if concerns else ''}
            </article>
            """
        )
    report = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Librarian recommendations</title><style>
:root{{color-scheme:dark}}body{{font-family:system-ui,sans-serif;background:#0f1115;color:#edf0f5;max-width:1200px;margin:auto;padding:2rem}}
header{{margin-bottom:2rem}}.grid{{display:grid;gap:1rem}}.card{{position:relative;background:#191d24;border:1px solid #343b47;border-radius:14px;padding:1.2rem 1.4rem}}
.score{{position:absolute;right:1rem;top:1rem;font-size:1.7rem;font-weight:750;color:#f0c45d}}h2{{padding-right:5rem;margin-top:0}}small,.meta{{color:#aab2bf}}h3{{font-size:.9rem;text-transform:uppercase;letter-spacing:.06em;color:#d9b45e;margin-bottom:.25rem}}ul{{margin-top:.25rem}}</style></head>
<body><header><h1>Dynamic recommendations</h1><p>Run {run.id} · {html.escape(run.provider)} · {html.escape(run.model or 'deterministic')}</p></header>
<div class="grid">{''.join(cards)}</div></body></html>"""
    (output_dir / "recommendations_dynamic.html").write_text(report, encoding="utf-8")


def run_recommendations(
    settings: Settings | None = None,
    *,
    result_count: int | None = None,
    llm_client: OllamaClient | None = None,
) -> RecommendationStats:
    settings = settings or Settings.from_env()
    upgrade_database(settings)
    result_count = result_count or settings.recommendation_result_count
    stats = RecommendationStats()
    owns_client = llm_client is None and settings.llm_enabled
    if settings.llm_enabled and llm_client is None:
        llm_client = OllamaClient(settings.llm_base_url, timeout=settings.llm_timeout)

    try:
        with session_scope(settings) as session:
            candidates = session.scalars(
                select(Candidate)
                .options(selectinload(Candidate.sources))
                .order_by(Candidate.id)
            ).all()
            excluded_candidate_ids = {
                value
                for value in session.scalars(
                    select(UserFeedback.candidate_id).where(
                        UserFeedback.candidate_id.is_not(None),
                        UserFeedback.action.in_(
                            ["not_interested", "hide", "already_own", "disliked"]
                        ),
                    )
                ).all()
                if value is not None
            }
            candidates = [
                candidate
                for candidate in candidates
                if candidate.id not in excluded_candidate_ids
            ]
            stats.candidates_examined = len(candidates)
            if not candidates:
                raise RuntimeError(
                    "No candidates are available. Run TMDb candidate generation first."
                )

            library_items = session.scalars(
                select(LibraryItem)
                .options(selectinload(LibraryItem.genres))
                .where(LibraryItem.media_type == "movie")
                .order_by(LibraryItem.id)
            ).all()
            library_by_id = {item.id: item for item in library_items}
            library_embeddings = session.scalars(
                select(Embedding).where(
                    Embedding.entity_type == "library_item",
                    Embedding.provider == "ollama",
                    Embedding.model == settings.embedding_model,
                )
            ).all()
            candidate_embeddings = {
                embedding.entity_id: embedding
                for embedding in session.scalars(
                    select(Embedding).where(
                        Embedding.entity_type == "candidate",
                        Embedding.provider == "ollama",
                        Embedding.model == settings.embedding_model,
                    )
                ).all()
            }

            library_embedding_rows = [
                embedding
                for embedding in library_embeddings
                if embedding.entity_id in library_by_id and embedding.vector_norm > 0
            ]
            library_matrix: np.ndarray[Any, Any] | None = None
            library_ids: list[int] = []
            if library_embedding_rows:
                library_ids = [embedding.entity_id for embedding in library_embedding_rows]
                library_matrix = np.stack(
                    [
                        unpack_vector(embedding.vector, embedding.dimensions)
                        / embedding.vector_norm
                        for embedding in library_embedding_rows
                    ]
                )

            source_totals = {
                candidate.id: sum(source.source_score for source in candidate.sources)
                for candidate in candidates
            }
            max_source = max(source_totals.values(), default=1.0) or 1.0
            max_popularity = max(
                (math.log1p(candidate.popularity) for candidate in candidates),
                default=1.0,
            ) or 1.0

            scored: list[dict[str, Any]] = []
            for candidate in candidates:
                evidence: list[tuple[LibraryItem, float]] = []
                similarity_score = 0.0
                candidate_embedding = candidate_embeddings.get(candidate.id)
                if library_matrix is not None and candidate_embedding is not None:
                    vector = unpack_vector(
                        candidate_embedding.vector, candidate_embedding.dimensions
                    )
                    if candidate_embedding.vector_norm > 0:
                        vector = vector / candidate_embedding.vector_norm
                    similarities = library_matrix @ vector
                    count = min(
                        settings.recommendation_evidence_count, similarities.size
                    )
                    if count:
                        top_indices = np.argpartition(similarities, -count)[-count:]
                        top_indices = top_indices[
                            np.argsort(similarities[top_indices])[::-1]
                        ]
                        evidence = [
                            (
                                library_by_id[library_ids[int(index)]],
                                float(similarities[int(index)]),
                            )
                            for index in top_indices
                        ]
                        similarity_score = max(
                            0.0,
                            min(
                                1.0,
                                0.65 * evidence[0][1]
                                + 0.35
                                * sum(value for _, value in evidence)
                                / len(evidence),
                            ),
                        )
                source_score = source_totals[candidate.id] / max_source
                quality = _quality_score(candidate)
                popularity = math.log1p(candidate.popularity) / max_popularity
                deterministic = 100.0 * (
                    0.40 * source_score
                    + 0.35 * similarity_score
                    + 0.20 * quality
                    + 0.05 * popularity
                )
                scored.append(
                    {
                        "candidate": candidate,
                        "deterministic": deterministic,
                        "evidence": evidence,
                    }
                )
            scored.sort(key=lambda value: value["deterministic"], reverse=True)
            stats.candidates_scored = len(scored)
            rerank_pool = scored[: max(result_count * 2, result_count)]

            run = RecommendationRun(
                status="running",
                provider="ollama" if settings.llm_enabled else "deterministic",
                model=settings.llm_model if settings.llm_enabled else "",
                settings_json=json.dumps(
                    {
                        "result_count": result_count,
                        "embedding_model": settings.embedding_model,
                        "llm_enabled": settings.llm_enabled,
                        "context_length": settings.llm_context_length,
                    }
                ),
            )
            session.add(run)
            session.flush()
            stats.run_id = run.id

            final_rows: list[dict[str, Any]] = []
            for entry in rerank_pool:
                candidate: Candidate = entry["candidate"]
                deterministic = float(entry["deterministic"])
                evidence: list[tuple[LibraryItem, float]] = entry["evidence"]
                llm_score: float | None = None
                confidence = "high" if deterministic >= 80 else "medium"
                explanation = (
                    "Selected from TMDb recommendation overlap and semantic similarity "
                    "to the verified Plex collection."
                )
                strengths = ["verified external candidate", "collection-derived scoring"]
                concerns: list[str] = []
                selected_evidence_ids = [item.id for item, _ in evidence]

                if settings.llm_enabled and llm_client is not None and evidence:
                    stats.llm_calls += 1
                    try:
                        response = llm_client.chat_structured(
                            model=settings.llm_model,
                            messages=_llm_messages(candidate, deterministic, evidence),
                            schema=_llm_schema(candidate.id, selected_evidence_ids),
                            context_length=settings.llm_context_length,
                            temperature=settings.llm_temperature,
                        )
                        if int(response.get("candidate_id", -1)) != candidate.id:
                            raise OllamaError("LLM returned the wrong candidate ID")
                        allowed = set(selected_evidence_ids)
                        returned_ids = [
                            int(value)
                            for value in response.get("because_you_own_ids", [])
                            if int(value) in allowed
                        ]
                        if returned_ids:
                            selected_evidence_ids = returned_ids
                        llm_score = float(response["compatibility_score"])
                        if not 0 <= llm_score <= 100:
                            raise OllamaError("LLM score was outside 0-100")
                        confidence = str(response["confidence"])
                        explanation = str(response["explanation"]).strip()
                        strengths = [str(value) for value in response.get("strengths", [])]
                        concerns = [str(value) for value in response.get("concerns", [])]
                    except (OllamaError, KeyError, TypeError, ValueError):
                        stats.llm_failures += 1
                        llm_score = None

                final_score = (
                    0.70 * deterministic + 0.30 * llm_score
                    if llm_score is not None
                    else deterministic
                )
                final_rows.append(
                    {
                        "candidate": candidate,
                        "deterministic": deterministic,
                        "llm_score": llm_score,
                        "final_score": final_score,
                        "confidence": confidence,
                        "explanation": explanation,
                        "strengths": strengths,
                        "concerns": concerns,
                        "evidence": [
                            pair
                            for pair in evidence
                            if pair[0].id in selected_evidence_ids
                        ],
                    }
                )

            final_rows.sort(key=lambda value: value["final_score"], reverse=True)
            final_rows = final_rows[:result_count]
            output_rows: list[dict[str, Any]] = []
            for rank, entry in enumerate(final_rows, 1):
                candidate = entry["candidate"]
                recommendation = Recommendation(
                    run_id=run.id,
                    candidate_id=candidate.id,
                    rank=rank,
                    deterministic_score=entry["deterministic"],
                    llm_score=entry["llm_score"],
                    final_score=entry["final_score"],
                    confidence=entry["confidence"],
                    explanation=entry["explanation"],
                    strengths_json=json.dumps(entry["strengths"]),
                    concerns_json=json.dumps(entry["concerns"]),
                    validated=True,
                )
                session.add(recommendation)
                session.flush()
                for item, similarity in entry["evidence"]:
                    session.add(
                        RecommendationEvidence(
                            recommendation_id=recommendation.id,
                            library_item_id=item.id,
                            similarity=similarity,
                            reason=_evidence_reason(candidate, item, similarity),
                        )
                    )
                evidence_titles = [
                    f"{item.title} ({item.year})" if item.year else item.title
                    for item, _ in entry["evidence"]
                ]
                output_rows.append(
                    {
                        "rank": rank,
                        "final_score": entry["final_score"],
                        "deterministic_score": entry["deterministic"],
                        "llm_score": entry["llm_score"] or "",
                        "confidence": entry["confidence"],
                        "title": candidate.title,
                        "year": candidate.year or "",
                        "tmdb_id": candidate.tmdb_id,
                        "imdb_id": candidate.imdb_id or "",
                        "genres": " | ".join(_json_list(candidate.genres_json)),
                        "because_you_own": " | ".join(evidence_titles),
                        "explanation": entry["explanation"],
                        "strengths": " | ".join(entry["strengths"]),
                        "concerns": " | ".join(entry["concerns"]),
                        "strengths_list": entry["strengths"],
                        "concerns_list": entry["concerns"],
                        "vote_count": candidate.vote_count,
                    }
                )
                stats.recommendations_saved += 1

            run.status = "completed"
            run.completed_at = datetime.now(timezone.utc)
            session.flush()
            _write_outputs(settings.output_dir, run, output_rows)
    finally:
        if owns_client and llm_client is not None:
            llm_client.close()
    return stats


def latest_recommendations(
    settings: Settings | None = None, limit: int = 25
) -> list[dict[str, Any]]:
    settings = settings or Settings.from_env()
    with session_scope(settings) as session:
        latest_run_id = session.scalar(select(func.max(RecommendationRun.id)))
        if latest_run_id is None:
            return []
        rows = session.scalars(
            select(Recommendation)
            .options(
                selectinload(Recommendation.candidate),
                selectinload(Recommendation.evidence).selectinload(
                    RecommendationEvidence.library_item
                ),
            )
            .where(Recommendation.run_id == latest_run_id)
            .order_by(Recommendation.rank)
            .limit(limit)
        ).all()
        return [
            {
                "rank": row.rank,
                "score": row.final_score,
                "confidence": row.confidence,
                "title": row.candidate.title,
                "year": row.candidate.year,
                "tmdb_id": row.candidate.tmdb_id,
                "explanation": row.explanation,
                "because_you_own": [
                    {
                        "title": evidence.library_item.title,
                        "year": evidence.library_item.year,
                        "similarity": evidence.similarity,
                        "reason": evidence.reason,
                    }
                    for evidence in row.evidence
                ],
            }
            for row in rows
        ]


def stats_to_json(stats: RecommendationStats) -> str:
    return json.dumps(asdict(stats), indent=2)
