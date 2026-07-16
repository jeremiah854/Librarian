from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from .settings import Settings


class DatabaseSafetyError(RuntimeError):
    """A database safety operation could not be completed."""


class UnsupportedDatabaseError(DatabaseSafetyError):
    """The configured database cannot be handled by SQLite safety tools."""


class BackupError(DatabaseSafetyError):
    """A database backup could not be created and validated."""


class IntegrityCheckError(DatabaseSafetyError):
    """A database integrity check could not be executed."""


@dataclass(frozen=True, slots=True)
class IntegrityCheckResult:
    ok: bool
    database_path: str
    messages: list[str]


@dataclass(frozen=True, slots=True)
class BackupResult:
    backup_path: str
    metadata_path: str
    created_at: str
    schema_revision: str | None
    source_database: str


def _database_path(settings: Settings) -> Path:
    path = settings.database_path
    if path is None:
        raise UnsupportedDatabaseError("database safety commands require a file-backed SQLite URL")
    return path


def _integrity_check_path(path: Path) -> IntegrityCheckResult:
    try:
        with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as connection:
            messages = [str(row[0]) for row in connection.execute("PRAGMA integrity_check")]
    except sqlite3.Error as exc:
        raise IntegrityCheckError(f"could not check SQLite database {path}: {exc}") from exc
    return IntegrityCheckResult(
        ok=messages == ["ok"],
        database_path=str(path),
        messages=messages,
    )


def integrity_check(settings: Settings) -> IntegrityCheckResult:
    path = _database_path(settings)
    if not path.is_file():
        raise IntegrityCheckError(f"SQLite database does not exist: {path}")
    return _integrity_check_path(path)


def _schema_revision(path: Path) -> str | None:
    try:
        with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as connection:
            row = connection.execute("SELECT version_num FROM alembic_version").fetchone()
    except sqlite3.OperationalError as exc:
        if "no such table" in str(exc):
            return None
        raise
    return str(row[0]) if row else None


def backup_database(settings: Settings) -> BackupResult:
    source = _database_path(settings)
    if not source.is_file():
        raise BackupError(f"SQLite database does not exist: {source}")

    try:
        schema_revision = _schema_revision(source)
    except sqlite3.Error as exc:
        raise BackupError(f"could not read schema revision from {source}: {exc}") from exc
    created = datetime.now(UTC)
    timestamp = created.strftime("%Y%m%dT%H%M%S.%fZ")
    revision_label = schema_revision or "unversioned"
    stem = f"librarian-{timestamp}-{revision_label}"
    backup_path = settings.backup_dir / f"{stem}.db"
    metadata_path = settings.backup_dir / f"{stem}.json"
    token = uuid4().hex
    temporary_backup = settings.backup_dir / f".{stem}.{token}.db.tmp"
    temporary_metadata = settings.backup_dir / f".{stem}.{token}.json.tmp"
    result = BackupResult(
        backup_path=str(backup_path),
        metadata_path=str(metadata_path),
        created_at=created.isoformat().replace("+00:00", "Z"),
        schema_revision=schema_revision,
        source_database=str(source),
    )

    try:
        settings.backup_dir.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(f"file:{source}?mode=ro", uri=True) as source_connection:
            with sqlite3.connect(temporary_backup) as backup_connection:
                source_connection.backup(backup_connection)
        check = _integrity_check_path(temporary_backup)
        if not check.ok:
            raise BackupError(
                f"backup integrity check failed: {', '.join(check.messages) or 'no result'}"
            )
        temporary_metadata.write_text(
            json.dumps(asdict(result), indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        temporary_backup.replace(backup_path)
        try:
            temporary_metadata.replace(metadata_path)
        except Exception:
            backup_path.unlink(missing_ok=True)
            raise
    except BackupError:
        raise
    except (OSError, sqlite3.Error, IntegrityCheckError) as exc:
        raise BackupError(f"could not back up SQLite database {source}: {exc}") from exc
    finally:
        temporary_backup.unlink(missing_ok=True)
        temporary_metadata.unlink(missing_ok=True)

    return result
