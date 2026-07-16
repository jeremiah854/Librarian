from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from typing import Any

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from .db import session_scope, upgrade_database
from .models import Candidate, Credit, Embedding, LibraryItem
from .providers.ollama import OllamaClient
from .settings import Settings
from .text import stable_hash


@dataclass(slots=True)
class EmbeddingStats:
    examined: int = 0
    generated: int = 0
    unchanged: int = 0
    library_items: int = 0
    candidates: int = 0
    dimensions: int = 0


def pack_vector(values: list[float]) -> tuple[bytes, int, float]:
    vector = np.asarray(values, dtype=np.float32)
    norm = float(np.linalg.norm(vector))
    return vector.tobytes(), int(vector.size), norm


def unpack_vector(payload: bytes, dimensions: int) -> np.ndarray[Any, np.dtype[np.float32]]:
    vector = np.frombuffer(payload, dtype=np.float32)
    if vector.size != dimensions:
        raise ValueError(f"Stored embedding has {vector.size} values, expected {dimensions}")
    return vector


def _credit_names(item: LibraryItem, role: str, limit: int) -> list[str]:
    return [
        credit.person_name
        for credit in sorted(
            (credit for credit in item.credits if credit.role == role),
            key=lambda credit: credit.billing_order or 0,
        )[:limit]
    ]


def library_item_text(item: LibraryItem) -> str:
    parts = [
        f"Title: {item.title}",
        f"Year: {item.year or 'unknown'}",
        f"Genres: {', '.join(genre.name for genre in item.genres)}",
        f"Directors: {', '.join(_credit_names(item, 'director', 5))}",
        f"Principal cast: {', '.join(_credit_names(item, 'actor', 12))}",
        f"Studio: {item.studio}",
        f"Summary: {item.summary}",
    ]
    return "\n".join(part for part in parts if not part.endswith(": "))[:12000]


def candidate_text(candidate: Candidate) -> str:
    def values(raw: str) -> str:
        try:
            parsed = json.loads(raw)
        except (TypeError, ValueError):
            return ""
        return ", ".join(str(value) for value in parsed)

    parts = [
        f"Title: {candidate.title}",
        f"Year: {candidate.year or 'unknown'}",
        f"Genres: {values(candidate.genres_json)}",
        f"Keywords: {values(candidate.keywords_json)}",
        f"Directors: {values(candidate.directors_json)}",
        f"Principal cast: {values(candidate.actors_json)}",
        f"Summary: {candidate.overview}",
    ]
    return "\n".join(part for part in parts if not part.endswith(": "))[:12000]


def generate_embeddings(
    settings: Settings | None = None,
    *,
    include_library: bool = True,
    include_candidates: bool = True,
    limit: int = 0,
    client: OllamaClient | None = None,
) -> EmbeddingStats:
    settings = settings or Settings.from_env()
    if not settings.embedding_enabled:
        raise RuntimeError("Embeddings are disabled")
    upgrade_database(settings)
    owns_client = client is None
    client = client or OllamaClient(
        settings.embedding_base_url, timeout=settings.llm_timeout
    )
    stats = EmbeddingStats()
    try:
        with session_scope(settings) as session:
            entities: list[tuple[str, int, str]] = []
            if include_library:
                statement = (
                    select(LibraryItem)
                    .options(
                        selectinload(LibraryItem.genres),
                        selectinload(LibraryItem.credits),
                    )
                    .where(LibraryItem.media_type == "movie")
                    .order_by(LibraryItem.id)
                )
                if limit > 0:
                    statement = statement.limit(limit)
                for item in session.scalars(statement).all():
                    entities.append(("library_item", item.id, library_item_text(item)))
                    stats.library_items += 1
            if include_candidates:
                statement = select(Candidate).order_by(Candidate.id)
                if limit > 0:
                    statement = statement.limit(limit)
                for candidate in session.scalars(statement).all():
                    entities.append(("candidate", candidate.id, candidate_text(candidate)))
                    stats.candidates += 1

            existing = {
                (embedding.entity_type, embedding.entity_id): embedding
                for embedding in session.scalars(
                    select(Embedding).where(
                        Embedding.provider == "ollama",
                        Embedding.model == settings.embedding_model,
                    )
                ).all()
            }
            pending: list[tuple[str, int, str, str, Embedding | None]] = []
            for entity_type, entity_id, text in entities:
                stats.examined += 1
                content_hash = stable_hash(text)
                current = existing.get((entity_type, entity_id))
                if current is not None and current.content_hash == content_hash:
                    stats.unchanged += 1
                    continue
                pending.append((entity_type, entity_id, text, content_hash, current))

            batch_size = max(1, settings.embedding_batch_size)
            for start in range(0, len(pending), batch_size):
                batch = pending[start : start + batch_size]
                vectors = client.embed(
                    settings.embedding_model, [entry[2] for entry in batch]
                )
                for entry, values in zip(batch, vectors, strict=True):
                    entity_type, entity_id, _, content_hash, current = entry
                    packed, dimensions, norm = pack_vector(values)
                    stats.dimensions = dimensions
                    embedding = current or Embedding(
                        entity_type=entity_type,
                        entity_id=entity_id,
                        provider="ollama",
                        model=settings.embedding_model,
                        content_hash=content_hash,
                        dimensions=dimensions,
                        vector=packed,
                    )
                    embedding.content_hash = content_hash
                    embedding.dimensions = dimensions
                    embedding.vector = packed
                    embedding.vector_norm = norm
                    if current is None:
                        session.add(embedding)
                    stats.generated += 1
                session.flush()
    finally:
        if owns_client:
            client.close()
    return stats


def stats_to_json(stats: EmbeddingStats) -> str:
    return json.dumps(asdict(stats), indent=2)
