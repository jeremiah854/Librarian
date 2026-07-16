from __future__ import annotations

import csv
import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from sqlalchemy import delete, insert, select
from sqlalchemy.orm import Session

from .db import session_scope, upgrade_database
from .models import (
    Collection,
    Credit,
    Genre,
    LibraryItem,
    MediaVariant,
    SyncRun,
    collection_items,
    library_item_genres,
)
from .settings import Settings
from .text import (
    normalize_title,
    parse_bool,
    parse_datetime,
    parse_float,
    parse_int,
    split_pipe,
    stable_hash,
)


@dataclass(slots=True)
class ImportStats:
    rows_seen: int = 0
    rows_created: int = 0
    rows_updated: int = 0
    rows_unchanged: int = 0
    movies: int = 0
    shows: int = 0
    collections: int = 0
    credits: int = 0
    genre_links: int = 0
    collection_links: int = 0


def _read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _chunks[T](values: list[T], size: int = 500) -> Iterable[list[T]]:
    for start in range(0, len(values), size):
        yield values[start : start + size]


def _item_values(media_type: str, row: dict[str, str], row_hash: str) -> dict[str, Any]:
    title = str(row.get("title") or "")
    values: dict[str, Any] = {
        "media_type": media_type,
        "library_name": str(row.get("library") or ""),
        "plex_rating_key": str(row.get("rating_key") or "").strip()
        or f"missing:{row_hash[:20]}",
        "title": title,
        "normalized_title": normalize_title(title),
        "sort_title": str(row.get("sort_title") or ""),
        "original_title": str(row.get("original_title") or ""),
        "year": parse_int(row.get("year")),
        "edition": str(row.get("edition") or "") if media_type == "movie" else "",
        "content_rating": str(row.get("content_rating") or ""),
        "studio": str(row.get("studio") or ""),
        "tagline": str(row.get("tagline") or "") if media_type == "movie" else "",
        "summary": str(row.get("summary") or ""),
        "duration_minutes": parse_float(row.get("duration_minutes"))
        if media_type == "movie"
        else None,
        "critic_rating": parse_float(row.get("critic_rating")),
        "audience_rating": parse_float(row.get("audience_rating")),
        "user_rating": parse_float(row.get("user_rating")),
        "view_count": (
            parse_int(row.get("view_count"))
            if media_type == "movie"
            else parse_int(row.get("viewed_episode_count"))
        )
        or 0,
        "imdb_id": str(row.get("imdb_id") or "").strip() or None,
        "tmdb_id": parse_int(row.get("tmdb_id")),
        "tvdb_id": parse_int(row.get("tvdb_id")),
        "plex_guid": str(row.get("plex_guid") or ""),
        "added_at": parse_datetime(row.get("added_at")),
        "updated_at": parse_datetime(row.get("updated_at")),
        "last_viewed_at": parse_datetime(row.get("last_viewed_at")),
        "originally_available_at": parse_datetime(row.get("originally_available_at")),
        "source_hash": row_hash,
        "synced_at": datetime.now(timezone.utc),
    }
    return values


def _apply_values(item: LibraryItem, values: dict[str, Any]) -> None:
    for key, value in values.items():
        setattr(item, key, value)


def _bulk_delete_for_items(session: Session, table: Any, column: Any, item_ids: list[int]) -> None:
    for chunk in _chunks(item_ids, 400):
        session.execute(delete(table).where(column.in_(chunk)))


def _bulk_insert(session: Session, table: Any, rows: list[dict[str, Any]], size: int = 4000) -> None:
    for chunk in _chunks(rows, size):
        session.execute(insert(table), chunk)


def _import_rows(
    session: Session,
    movies: list[dict[str, str]],
    shows: list[dict[str, str]],
    stats: ImportStats,
) -> list[tuple[LibraryItem, str, dict[str, str]]]:
    existing = session.scalars(select(LibraryItem)).all()
    by_plex = {
        (item.media_type, item.plex_rating_key): item
        for item in existing
        if item.plex_rating_key
    }
    by_title = {
        (item.media_type, item.normalized_title, item.year, item.library_name): item
        for item in existing
    }
    changed: list[tuple[LibraryItem, str, dict[str, str]]] = []

    for media_type, rows in (("movie", movies), ("show", shows)):
        for row in rows:
            stats.rows_seen += 1
            row_hash = stable_hash(row)
            values = _item_values(media_type, row, row_hash)
            plex_key = (media_type, values["plex_rating_key"])
            title_key = (
                media_type,
                values["normalized_title"],
                values["year"],
                values["library_name"],
            )
            raw_rating_key = str(row.get("rating_key") or "").strip()
            item = (
                by_plex.get(plex_key)
                if raw_rating_key
                else by_title.get(title_key)
            )
            if item is not None and item.source_hash == row_hash:
                stats.rows_unchanged += 1
                continue
            if item is None:
                item = LibraryItem(**values)
                session.add(item)
                by_plex[plex_key] = item
                by_title[title_key] = item
                stats.rows_created += 1
            else:
                _apply_values(item, values)
                stats.rows_updated += 1
            changed.append((item, media_type, row))

    session.flush()
    return changed


def _replace_metadata(
    session: Session,
    changed: list[tuple[LibraryItem, str, dict[str, str]]],
    stats: ImportStats,
) -> None:
    if not changed:
        return
    item_ids = [item.id for item, _, _ in changed]
    _bulk_delete_for_items(session, Credit, Credit.library_item_id, item_ids)
    _bulk_delete_for_items(session, MediaVariant, MediaVariant.library_item_id, item_ids)
    _bulk_delete_for_items(
        session, library_item_genres, library_item_genres.c.library_item_id, item_ids
    )
    _bulk_delete_for_items(
        session, collection_items, collection_items.c.library_item_id, item_ids
    )

    genre_names = sorted(
        {
            name
            for _, _, row in changed
            for name in split_pipe(row.get("genres"))
        },
        key=str.casefold,
    )
    genres = {genre.name.casefold(): genre for genre in session.scalars(select(Genre)).all()}
    for name in genre_names:
        if name.casefold() not in genres:
            genre = Genre(name=name)
            session.add(genre)
            genres[name.casefold()] = genre
    session.flush()

    collection_keys = sorted(
        {
            (item.library_name, name)
            for item, _, row in changed
            for name in split_pipe(row.get("collections"))
        },
        key=lambda value: (value[0].casefold(), value[1].casefold()),
    )
    collections = {
        (collection.library_name.casefold(), collection.title.casefold()): collection
        for collection in session.scalars(select(Collection)).all()
    }
    for library_name, name in collection_keys:
        key = (library_name.casefold(), name.casefold())
        if key not in collections:
            collection = Collection(
                library_name=library_name,
                title=name,
                normalized_title=normalize_title(name),
            )
            session.add(collection)
            collections[key] = collection
    session.flush()

    credit_rows: list[dict[str, Any]] = []
    media_rows: list[dict[str, Any]] = []
    genre_rows: list[dict[str, Any]] = []
    collection_rows: list[dict[str, Any]] = []

    for item, media_type, row in changed:
        for role, field in (
            ("director", "directors"),
            ("writer", "writers"),
            ("actor", "actors"),
        ):
            for order, person_name in enumerate(split_pipe(row.get(field))):
                credit_rows.append(
                    {
                        "library_item_id": item.id,
                        "role": role,
                        "person_name": person_name,
                        "billing_order": order,
                    }
                )
        for name in dict.fromkeys(split_pipe(row.get("genres"))):
            genre_rows.append(
                {
                    "library_item_id": item.id,
                    "genre_id": genres[name.casefold()].id,
                }
            )
        for name in dict.fromkeys(split_pipe(row.get("collections"))):
            collection = collections[(item.library_name.casefold(), name.casefold())]
            collection_rows.append(
                {"collection_id": collection.id, "library_item_id": item.id}
            )
        if media_type == "movie":
            media_rows.append(
                {
                    "library_item_id": item.id,
                    "media_count": parse_int(row.get("media_count")) or 0,
                    "edition_count": parse_int(row.get("edition_count")) or 0,
                    "file_count": parse_int(row.get("file_count")) or 0,
                    "total_size_bytes": parse_int(row.get("total_size_bytes")) or 0,
                    "total_size_gb": parse_float(row.get("total_size_gb")) or 0.0,
                    "video_resolutions_json": json.dumps(
                        split_pipe(row.get("video_resolutions"))
                    ),
                    "video_codecs_json": json.dumps(
                        split_pipe(row.get("video_codecs"))
                    ),
                    "dynamic_ranges_json": json.dumps(
                        split_pipe(row.get("video_dynamic_ranges"))
                    ),
                    "containers_json": json.dumps(split_pipe(row.get("containers"))),
                    "bitrates_json": json.dumps(split_pipe(row.get("bitrates_kbps"))),
                    "audio_codecs_json": json.dumps(
                        split_pipe(row.get("audio_codecs"))
                    ),
                    "audio_channels_json": json.dumps(
                        split_pipe(row.get("audio_channels"))
                    ),
                    "audio_layouts_json": json.dumps(
                        split_pipe(row.get("audio_channel_layouts"))
                    ),
                    "file_paths_json": json.dumps(split_pipe(row.get("file_paths"))),
                }
            )

    _bulk_insert(session, Credit, credit_rows)
    _bulk_insert(session, MediaVariant, media_rows)
    _bulk_insert(session, library_item_genres, genre_rows)
    _bulk_insert(session, collection_items, collection_rows)
    stats.credits = len(credit_rows)
    stats.genre_links = len(genre_rows)
    stats.collection_links = len(collection_rows)


def _import_collection_metadata(
    session: Session, rows: list[dict[str, str]]
) -> int:
    existing = {
        (collection.library_name.casefold(), collection.title.casefold()): collection
        for collection in session.scalars(select(Collection)).all()
    }
    count = 0
    for row in rows:
        title = str(row.get("title") or "").strip()
        if not title:
            continue
        library_name = str(row.get("library") or "")
        key = (library_name.casefold(), title.casefold())
        collection = existing.get(key)
        if collection is None:
            collection = Collection(
                library_name=library_name,
                title=title,
                normalized_title=normalize_title(title),
            )
            session.add(collection)
            existing[key] = collection
        collection.plex_rating_key = str(row.get("rating_key") or "")
        collection.subtype = str(row.get("subtype") or "")
        collection.smart = parse_bool(row.get("smart"))
        collection.child_count = parse_int(row.get("child_count")) or 0
        collection.summary = str(row.get("summary") or "")
        collection.added_at = parse_datetime(row.get("added_at"))
        collection.updated_at = parse_datetime(row.get("updated_at"))
        count += 1
    return count


def import_export_directory(
    input_dir: Path, settings: Settings | None = None
) -> ImportStats:
    settings = settings or Settings.from_env()
    upgrade_database(settings)
    movies = _read_csv(input_dir / "movies.csv")
    shows = _read_csv(input_dir / "shows.csv")
    collections = _read_csv(input_dir / "collections.csv")
    stats = ImportStats(movies=len(movies), shows=len(shows))

    with session_scope(settings) as session:
        sync = SyncRun(
            source="csv",
            status="running",
            source_path=str(input_dir),
            started_at=datetime.now(timezone.utc),
        )
        session.add(sync)
        session.flush()
        try:
            changed = _import_rows(session, movies, shows, stats)
            _replace_metadata(session, changed, stats)
            stats.collections = _import_collection_metadata(session, collections)
            sync.status = "completed"
            sync.rows_seen = stats.rows_seen
            sync.rows_created = stats.rows_created
            sync.rows_updated = stats.rows_updated
            sync.rows_unchanged = stats.rows_unchanged
            sync.completed_at = datetime.now(timezone.utc)
        except Exception as exc:
            sync.status = "failed"
            sync.error = str(exc)
            sync.completed_at = datetime.now(timezone.utc)
            raise
    return stats


def stats_json(stats: ImportStats) -> str:
    return json.dumps(asdict(stats), indent=2)
