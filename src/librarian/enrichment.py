from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, selectinload

from .db import session_scope, upgrade_database
from .models import (
    Candidate,
    CandidateSource,
    ExternalRating,
    LibraryItem,
    ProviderRecord,
)
from .providers.tmdb import TMDbClient
from .settings import Settings
from .text import normalize_title, parse_int, stable_hash


@dataclass(slots=True)
class EnrichmentStats:
    examined: int = 0
    matched: int = 0
    unmatched: int = 0
    details_cached: int = 0


@dataclass(slots=True)
class CandidateStats:
    seeds: int = 0
    raw_results: int = 0
    excluded_owned: int = 0
    candidates_saved: int = 0
    sources_saved: int = 0


def _year_from_date(value: Any) -> int | None:
    raw = str(value or "")
    return parse_int(raw[:4]) if len(raw) >= 4 else None


def _cache_provider_record(
    session: Session,
    *,
    provider: str,
    entity_type: str,
    external_id: str,
    payload: dict[str, Any],
    cache_days: int,
    library_item_id: int | None = None,
    candidate_id: int | None = None,
) -> ProviderRecord:
    record = session.scalar(
        select(ProviderRecord).where(
            ProviderRecord.provider == provider,
            ProviderRecord.entity_type == entity_type,
            ProviderRecord.external_id == external_id,
        )
    )
    if record is None:
        record = ProviderRecord(
            provider=provider,
            entity_type=entity_type,
            external_id=external_id,
        )
        session.add(record)
    now = datetime.now(UTC)
    record.library_item_id = library_item_id
    record.candidate_id = candidate_id
    record.http_status = 200
    record.payload_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    record.payload_hash = stable_hash(payload)
    record.fetched_at = now
    record.expires_at = now + timedelta(days=cache_days)
    return record


def _upsert_external_rating(
    session: Session,
    *,
    entity_type: str,
    entity_id: int,
    provider: str,
    rating_type: str,
    score: float,
    scale: float,
    vote_count: int | None,
    source_label: str,
) -> ExternalRating:
    rating = session.scalar(
        select(ExternalRating).where(
            ExternalRating.entity_type == entity_type,
            ExternalRating.entity_id == entity_id,
            ExternalRating.provider == provider,
            ExternalRating.rating_type == rating_type,
        )
    )
    if rating is None:
        rating = ExternalRating(
            entity_type=entity_type,
            entity_id=entity_id,
            provider=provider,
            rating_type=rating_type,
            score=score,
            scale=scale,
            normalized_score=score / scale if scale else 0.0,
            vote_count=vote_count,
            source_label=source_label,
        )
        session.add(rating)
    else:
        rating.score = score
        rating.scale = scale
        rating.normalized_score = score / scale if scale else 0.0
        rating.vote_count = vote_count
        rating.source_label = source_label
        rating.fetched_at = datetime.now(UTC)
    return rating


def _best_search_match(item: LibraryItem, results: list[dict[str, Any]]) -> dict[str, Any] | None:
    target_title = normalize_title(item.title)
    target_original = normalize_title(item.original_title)
    best: tuple[float, dict[str, Any]] | None = None
    for result in results:
        result_title = normalize_title(result.get("title"))
        original_title = normalize_title(result.get("original_title"))
        result_year = _year_from_date(result.get("release_date"))
        title_score = 0.0
        if result_title == target_title or original_title == target_title:
            title_score = 1.0
        elif target_original and (
            result_title == target_original or original_title == target_original
        ):
            title_score = 0.95
        elif target_title and target_title in {result_title, original_title}:
            title_score = 0.8
        year_score = 1.0 if item.year and result_year == item.year else 0.4
        if item.year and result_year and abs(result_year - item.year) == 1:
            year_score = 0.8
        score = 0.8 * title_score + 0.2 * year_score
        if best is None or score > best[0]:
            best = (score, result)
    return best[1] if best and best[0] >= 0.76 else None


def enrich_library_with_tmdb(
    settings: Settings | None = None,
    *,
    limit: int = 0,
    force: bool = False,
    client: TMDbClient | None = None,
) -> EnrichmentStats:
    settings = settings or Settings.from_env()
    errors = settings.validate_for_tmdb()
    if errors:
        raise RuntimeError("; ".join(errors))
    upgrade_database(settings)
    owns_client = client is None
    client = client or TMDbClient(
        settings.tmdb_access_token,
        language=settings.tmdb_language,
        region=settings.tmdb_region,
        timeout=settings.tmdb_timeout,
    )
    stats = EnrichmentStats()
    try:
        with session_scope(settings) as session:
            statement = select(LibraryItem).where(LibraryItem.media_type == "movie")
            if not force:
                statement = statement.where(LibraryItem.tmdb_id.is_(None))
            statement = statement.order_by(LibraryItem.id)
            if limit > 0:
                statement = statement.limit(limit)
            items = session.scalars(statement).all()
            for item in items:
                stats.examined += 1
                match: dict[str, Any] | None = None
                if item.imdb_id:
                    matches = client.find_by_imdb(item.imdb_id)
                    match = matches[0] if matches else None
                if match is None:
                    match = _best_search_match(item, client.search_movie(item.title, item.year))
                if match is None or not parse_int(match.get("id")):
                    stats.unmatched += 1
                    continue
                item.tmdb_id = int(match["id"])
                details = client.movie_details(item.tmdb_id)
                external = details.get("external_ids") or {}
                if not item.imdb_id and external.get("imdb_id"):
                    item.imdb_id = str(external["imdb_id"])
                _cache_provider_record(
                    session,
                    provider="tmdb",
                    entity_type="movie",
                    external_id=str(item.tmdb_id),
                    payload=details,
                    cache_days=settings.provider_cache_days,
                    library_item_id=item.id,
                )
                if details.get("vote_average") is not None:
                    _upsert_external_rating(
                        session,
                        entity_type="library_item",
                        entity_id=item.id,
                        provider="tmdb",
                        rating_type="user",
                        score=float(details.get("vote_average") or 0.0),
                        scale=10.0,
                        vote_count=int(details.get("vote_count") or 0),
                        source_label="TMDb user rating",
                    )
                stats.matched += 1
                stats.details_cached += 1
                if stats.examined % 25 == 0:
                    session.flush()
    finally:
        if owns_client:
            client.close()
    return stats


def _seed_score(item: LibraryItem) -> float:
    external_rating = max(item.critic_rating or 0.0, item.audience_rating or 0.0)
    personal = (item.user_rating or 0.0) * 2.0
    watched = min(item.view_count, 5) * 1.5
    recency = 0.0
    if item.last_viewed_at:
        recency = 2.0
    return personal + watched + external_rating + recency


def select_seed_items(session: Session, count: int) -> list[LibraryItem]:
    items = session.scalars(
        select(LibraryItem)
        .options(selectinload(LibraryItem.genres), selectinload(LibraryItem.credits))
        .where(LibraryItem.media_type == "movie", LibraryItem.tmdb_id.is_not(None))
    ).all()
    items.sort(key=lambda item: (-_seed_score(item), item.title.casefold()))
    selected: list[LibraryItem] = []
    decade_counts: dict[int, int] = {}
    for item in items:
        decade = (item.year or 0) // 10 * 10
        if decade_counts.get(decade, 0) >= max(3, count // 5):
            continue
        selected.append(item)
        decade_counts[decade] = decade_counts.get(decade, 0) + 1
        if len(selected) >= count:
            break
    return selected


def _candidate_details(payload: dict[str, Any]) -> dict[str, Any]:
    credits = payload.get("credits") or {}
    crew = credits.get("crew") or []
    cast = credits.get("cast") or []
    keywords_payload = payload.get("keywords") or {}
    keywords = keywords_payload.get("keywords") or keywords_payload.get("results") or []
    genres = payload.get("genres") or []
    external = payload.get("external_ids") or {}
    return {
        "tmdb_id": int(payload["id"]),
        "imdb_id": str(external.get("imdb_id") or "") or None,
        "title": str(payload.get("title") or payload.get("original_title") or ""),
        "normalized_title": normalize_title(payload.get("title") or payload.get("original_title")),
        "year": _year_from_date(payload.get("release_date")),
        "overview": str(payload.get("overview") or ""),
        "genres_json": json.dumps(
            [str(value.get("name")) for value in genres if value.get("name")]
        ),
        "keywords_json": json.dumps(
            [str(value.get("name")) for value in keywords if value.get("name")]
        ),
        "directors_json": json.dumps(
            [
                str(value.get("name"))
                for value in crew
                if value.get("job") == "Director" and value.get("name")
            ]
        ),
        "actors_json": json.dumps(
            [str(value.get("name")) for value in cast[:20] if value.get("name")]
        ),
        "vote_average": float(payload.get("vote_average") or 0.0),
        "vote_count": int(payload.get("vote_count") or 0),
        "popularity": float(payload.get("popularity") or 0.0),
        "poster_path": str(payload.get("poster_path") or ""),
        "original_language": str(payload.get("original_language") or ""),
        "provider_payload_hash": stable_hash(payload),
        "last_seen_at": datetime.now(UTC),
    }


def generate_tmdb_candidates(
    settings: Settings | None = None,
    *,
    seed_count: int | None = None,
    candidate_count: int | None = None,
    pages: int = 1,
    client: TMDbClient | None = None,
) -> CandidateStats:
    settings = settings or Settings.from_env()
    errors = settings.validate_for_tmdb()
    if errors:
        raise RuntimeError("; ".join(errors))
    upgrade_database(settings)
    owns_client = client is None
    client = client or TMDbClient(
        settings.tmdb_access_token,
        language=settings.tmdb_language,
        region=settings.tmdb_region,
        timeout=settings.tmdb_timeout,
    )
    seed_count = seed_count or settings.recommendation_seed_count
    candidate_count = candidate_count or settings.recommendation_candidate_count
    stats = CandidateStats()
    try:
        with session_scope(settings) as session:
            seeds = select_seed_items(session, seed_count)
            stats.seeds = len(seeds)
            owned_movies = session.scalars(
                select(LibraryItem).where(LibraryItem.media_type == "movie")
            ).all()
            owned_tmdb = {
                int(value)
                for value in session.scalars(
                    select(LibraryItem.tmdb_id).where(LibraryItem.tmdb_id.is_not(None))
                ).all()
                if value is not None
            }
            owned_title_year = {
                (item.normalized_title, item.year) for item in owned_movies
            }
            owned_imdb = {item.imdb_id for item in owned_movies if item.imdb_id}
            aggregate: dict[int, dict[str, Any]] = {}
            for seed in seeds:
                assert seed.tmdb_id is not None
                for source_type, rank, result in client.recommendation_sources(seed.tmdb_id, pages):
                    stats.raw_results += 1
                    tmdb_id = parse_int(result.get("id"))
                    if tmdb_id is None:
                        continue
                    title = result.get("title") or result.get("original_title") or ""
                    title_year = (
                        normalize_title(title),
                        _year_from_date(result.get("release_date")),
                    )
                    if tmdb_id in owned_tmdb or title_year in owned_title_year:
                        stats.excluded_owned += 1
                        continue
                    weight = 1.0 if source_type == "tmdb_recommendation" else 0.72
                    score = weight / math.sqrt(max(rank, 1))
                    entry = aggregate.setdefault(
                        tmdb_id, {"payload": result, "score": 0.0, "sources": []}
                    )
                    entry["score"] += score
                    entry["sources"].append((seed.id, source_type, rank, score))
            ordered = sorted(aggregate.items(), key=lambda value: value[1]["score"], reverse=True)
            # Candidate rows are retained as a provider cache/history, but source rows
            # represent the current recommendation-generation pass. Clearing them here
            # prevents stale candidates from remaining eligible after seeds or provider
            # results change. The surrounding transaction restores the previous state if
            # provider retrieval fails partway through the refresh.
            session.execute(delete(CandidateSource))
            for tmdb_id, aggregate_entry in ordered:
                if stats.candidates_saved >= candidate_count:
                    break
                details = client.movie_details(tmdb_id)
                values = _candidate_details(details)
                if (
                    (values["imdb_id"] and values["imdb_id"] in owned_imdb)
                    or (values["normalized_title"], values["year"]) in owned_title_year
                ):
                    stats.excluded_owned += 1
                    continue
                candidate = session.scalar(select(Candidate).where(Candidate.tmdb_id == tmdb_id))
                if candidate is None:
                    candidate = Candidate(**values)
                    session.add(candidate)
                else:
                    for key, value in values.items():
                        setattr(candidate, key, value)
                session.flush()
                session.execute(
                    delete(CandidateSource).where(CandidateSource.candidate_id == candidate.id)
                )
                _cache_provider_record(
                    session,
                    provider="tmdb",
                    entity_type="candidate_movie",
                    external_id=str(tmdb_id),
                    payload=details,
                    cache_days=settings.provider_cache_days,
                    candidate_id=candidate.id,
                )
                if details.get("vote_average") is not None:
                    _upsert_external_rating(
                        session,
                        entity_type="candidate",
                        entity_id=candidate.id,
                        provider="tmdb",
                        rating_type="user",
                        score=float(details.get("vote_average") or 0.0),
                        scale=10.0,
                        vote_count=int(details.get("vote_count") or 0),
                        source_label="TMDb user rating",
                    )
                source_map: dict[tuple[int, str], tuple[int, float]] = {}
                for seed_id, source_type, rank, source_score in aggregate_entry["sources"]:
                    key = (seed_id, source_type)
                    previous = source_map.get(key)
                    if previous is None or rank < previous[0]:
                        source_map[key] = (rank, source_score)
                for (seed_id, source_type), (rank, source_score) in source_map.items():
                    session.add(
                        CandidateSource(
                            candidate_id=candidate.id,
                            seed_library_item_id=seed_id,
                            source_type=source_type,
                            source_rank=rank,
                            source_score=source_score,
                        )
                    )
                    stats.sources_saved += 1
                stats.candidates_saved += 1
    finally:
        if owns_client:
            client.close()
    return stats


def stats_to_json(stats: EnrichmentStats | CandidateStats) -> str:
    return json.dumps(asdict(stats), indent=2)
