from __future__ import annotations

import csv
from pathlib import Path

from sqlalchemy import func, select

from librarian.db import current_revision, session_scope
from librarian.importer import import_export_directory
from librarian.models import Credit, LibraryItem, SyncRun


def _write(path: Path, fields: list[str], rows: list[dict[str, object]]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def test_csv_import_is_fast_idempotent_and_preserves_editions(
    configured_settings, tmp_path: Path
) -> None:
    export_dir = tmp_path / "export"
    export_dir.mkdir()
    fields = [
        "library",
        "rating_key",
        "title",
        "year",
        "edition",
        "genres",
        "directors",
        "writers",
        "actors",
        "collections",
        "tmdb_id",
        "imdb_id",
        "video_resolutions",
        "file_paths",
    ]
    _write(
        export_dir / "movies.csv",
        fields,
        [
            {
                "library": "Movies",
                "rating_key": "1",
                "title": "Example Film",
                "year": 1999,
                "edition": "Theatrical",
                "genres": "Action | Science Fiction",
                "directors": "Director One",
                "writers": "Writer One",
                "actors": "Actor One | Actor Two",
                "collections": "Example Collection",
                "tmdb_id": "101",
                "imdb_id": "tt0000101",
                "video_resolutions": "1080",
                "file_paths": "/media/example.mkv",
            },
            {
                "library": "Movies",
                "rating_key": "2",
                "title": "Example Film",
                "year": 1999,
                "edition": "Director's Cut",
                "genres": "Action | Science Fiction",
                "directors": "Director One",
                "writers": "Writer One",
                "actors": "Actor One | Actor Three",
                "collections": "Example Collection",
                "tmdb_id": "101",
                "imdb_id": "tt0000101",
                "video_resolutions": "4k",
                "file_paths": "/media/example-directors-cut.mkv",
            },
        ],
    )
    _write(export_dir / "shows.csv", ["library", "rating_key", "title", "year"], [])
    _write(export_dir / "collections.csv", ["library", "title"], [])

    first = import_export_directory(export_dir, configured_settings)
    assert first.rows_created == 2
    assert first.rows_updated == 0
    assert current_revision(configured_settings) == "0002"

    with session_scope(configured_settings) as session:
        assert session.scalar(select(func.count()).select_from(LibraryItem)) == 2
        assert session.scalar(select(func.count()).select_from(Credit)) == 8
        editions = session.scalars(
            select(LibraryItem.edition).order_by(LibraryItem.plex_rating_key)
        ).all()
        assert editions == ["Theatrical", "Director's Cut"]

    second = import_export_directory(export_dir, configured_settings)
    assert second.rows_created == 0
    assert second.rows_updated == 0
    assert second.rows_unchanged == 2
    with session_scope(configured_settings) as session:
        assert session.scalar(select(func.count()).select_from(SyncRun)) == 2
