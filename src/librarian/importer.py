from __future__ import annotations

import csv
import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .db import session_scope, upgrade_database
from .models import (
    Collection,
    Credit,
    Genre,
    LibraryItem,
    MediaVariant,
    SyncRun,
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


def _read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


class CSVLibraryImporter:
    def __init__(self, session: Session) -> None:
        self.session = session
        existing_items = session.scalars(select(LibraryItem)).all()
        self._items_by_plex: dict[tuple[str, str], LibraryItem] = {
            (item.media_type, item.plex_rating_key): item
            for item in existing_items
            if item.plex_rating_key
        }
        self._items_by_title: dict[tuple[str, str, int | None, str], LibraryItem] = {
            (item.media_type, item.normalized_title, item.year, item.library_name): item
            for item in existing_items
        }
        self._genres: dict[str, Genre] = {
            genre.name.casefold(): genre for genre in session.scalars(select(Genre)).all()
        }
        self._collections: dict[tuple[str, str], Collection] = {
            (collection.library_name.casefold(), collection.title.casefold()): collection
            for collection in session.scalars(select(Collection)).all()
        }

    def _genre(self, name: str) -> Genre:
        key = name.casefold()
        genre = self._genres.get(key)
        if genre is None:
            genre = Genre(name=name)
            self.session.add(genre)
            self.session.flush()
            self._genres[key] = genre
        return genre

    def _collection(self, library_name: str, title: str) -> Collection:
        key = (library_name.casefold(), title.casefold())
        collection = self._collections.get(key)
        if collection is None:
            collection = Collection(
                library_name=library_name,
                title=title,
                normalized_title=normalize_title(title),
            )
            self.session.add(collection)
            self.session.flush()
            self._collections[key] = collection
        return collection

    def _find_item(self, media_type: str, row: dict[str, str]) -> LibraryItem | None:
        rating_key = str(row.get("rating_key") or "").strip()
        if rating_key:
            item = self._items_by_plex.get((media_type, rating_key))
            if item is not None:
                return item
        title = normalize_title(row.get("title"))
        year = parse_int(row.get("year"))
        library_name = str(row.get("library") or "")
        return self._items_by_title.get((media_type, title, year, library_name))

    def _apply_common(
        self, item: LibraryItem, media_type: str, row: dict[str, str]
    ) -> None:
        item.media_type = media_type
        item.library_name = str(row.get("library") or "")
        item.plex_rating_key = str(row.get("rating_key") or "")
        item.title = str(row.get("title") or "")
        item.normalized_title = normalize_title(item.title)
        item.sort_title = str(row.get("sort_title") or "")
        item.original_title = str(row.get("original_title") or "")
        item.year = parse_int(row.get("year"))
        item.content_rating = str(row.get("content_rating") or "")
        item.studio = str(row.get("studio") or "")
        item.summary = str(row.get("summary") or "")
        item.critic_rating = parse_float(row.get("critic_rating"))
        item.audience_rating = parse_float(row.get("audience_rating"))
        item.user_rating = parse_float(row.get("user_rating"))
        item.last_viewed_at = parse_datetime(row.get("last_viewed_at"))
        item.added_at = parse_datetime(row.get("added_at"))
        item.updated_at = parse_datetime(row.get("updated_at"))
        item.originally_available_at = parse_datetime(row.get("originally_available_at"))
        item.imdb_id = str(row.get("imdb_id") or "").strip() or None
        item.tmdb_id = parse_int(row.get("tmdb_id"))
        item.tvdb_id = parse_int(row.get("tvdb_id"))
        item.plex_guid = str(row.get("plex_guid") or "")
        item.genres = [self._genre(name) for name in split_pipe(row.get("genres"))]

    def _replace_credits(
        self, item: LibraryItem, row: dict[str, str], *, existing: bool
    ) -> None:
        if existing:
            self.session.execute(delete(Credit).where(Credit.library_item_id == item.id))
        credits: list[Credit] = []
        role_fields = (("director", "directors"), ("writer", "writers"), ("actor", "actors"))
        for role, field in role_fields:
            for order, name in enumerate(split_pipe(row.get(field))):
                credits.append(Credit(role=role, person_name=name, billing_order=order))
        item.credits = credits

    def _replace_media(
        self, item: LibraryItem, row: dict[str, str], *, existing: bool
    ) -> None:
        if existing:
            self.session.execute(
                delete(MediaVariant).where(MediaVariant.library_item_id == item.id)
            )
        item.media_variants = [
            MediaVariant(
                media_count=parse_int(row.get("media_count")) or 0,
                edition_count=parse_int(row.get("edition_count")) or 0,
                file_count=parse_int(row.get("file_count")) or 0,
                total_size_bytes=parse_int(row.get("total_size_bytes")) or 0,
                total_size_gb=parse_float(row.get("total_size_gb")) or 0.0,
                video_resolutions_json=json.dumps(split_pipe(row.get("video_resolutions"))),
                video_codecs_json=json.dumps(split_pipe(row.get("video_codecs"))),
                dynamic_ranges_json=json.dumps(
                    split_pipe(row.get("video_dynamic_ranges"))
                ),
                containers_json=json.dumps(split_pipe(row.get("containers"))),
                bitrates_json=json.dumps(split_pipe(row.get("bitrates_kbps"))),
                audio_codecs_json=json.dumps(split_pipe(row.get("audio_codecs"))),
                audio_channels_json=json.dumps(split_pipe(row.get("audio_channels"))),
                audio_layouts_json=json.dumps(
                    split_pipe(row.get("audio_channel_layouts"))
                ),
                file_paths_json=json.dumps(split_pipe(row.get("file_paths"))),
            )
        ]

    def import_item(self, media_type: str, row: dict[str, str]) -> str:
        row_hash = stable_hash(row)
        item = self._find_item(media_type, row)
        created = item is None
        if item is None:
            item = LibraryItem(
                media_type=media_type,
                library_name="",
                plex_rating_key="",
                title="",
                normalized_title="",
            )
            self.session.add(item)
        elif item.source_hash == row_hash:
            item.synced_at = datetime.now(timezone.utc)
            return "unchanged"

        self._apply_common(item, media_type, row)
        if media_type == "movie":
            item.edition = str(row.get("edition") or "")
            item.tagline = str(row.get("tagline") or "")
            item.duration_minutes = parse_float(row.get("duration_minutes"))
            item.view_count = parse_int(row.get("view_count")) or 0
        else:
            item.duration_minutes = None
            item.view_count = parse_int(row.get("viewed_episode_count")) or 0

        item.source_hash = row_hash
        item.synced_at = datetime.now(timezone.utc)
        self.session.flush()
        self._replace_credits(item, row, existing=not created)
        if media_type == "movie":
            self._replace_media(item, row, existing=not created)
        item.collections = [
            self._collection(item.library_name, title)
            for title in split_pipe(row.get("collections"))
        ]
        if item.plex_rating_key:
            self._items_by_plex[(media_type, item.plex_rating_key)] = item
        self._items_by_title[(
            media_type, item.normalized_title, item.year, item.library_name
        )] = item
        return "created" if created else "updated"

    def import_collections(self, rows: list[dict[str, str]]) -> int:
        count = 0
        for row in rows:
            title = str(row.get("title") or "").strip()
            if not title:
                continue
            collection = self._collection(str(row.get("library") or ""), title)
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
        importer = CSVLibraryImporter(session)
        try:
            for media_type, rows in (("movie", movies), ("show", shows)):
                for row in rows:
                    stats.rows_seen += 1
                    result = importer.import_item(media_type, row)
                    if result == "created":
                        stats.rows_created += 1
                    elif result == "updated":
                        stats.rows_updated += 1
                    else:
                        stats.rows_unchanged += 1
                    if stats.rows_seen % 250 == 0:
                        session.flush()
            stats.collections = importer.import_collections(collections)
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
