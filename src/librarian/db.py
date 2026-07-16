from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from importlib.resources import as_file, files
from typing import Any

from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, create_engine, event, func, inspect, select
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session, sessionmaker

from .database_safety import BackupResult, backup_database
from .models import (
    Candidate,
    Embedding,
    ExternalRating,
    LibraryItem,
    Recommendation,
    RecommendationRun,
)
from .settings import Settings


def ensure_database_parent(settings: Settings) -> None:
    path = settings.database_path
    if path is not None:
        path.parent.mkdir(parents=True, exist_ok=True)


def create_db_engine(settings: Settings | None = None) -> Engine:
    settings = settings or Settings.from_env()
    ensure_database_parent(settings)
    connect_args: dict[str, Any] = {}
    if settings.database_url.startswith("sqlite:"):
        connect_args["check_same_thread"] = False
    engine = create_engine(
        settings.database_url,
        future=True,
        pool_pre_ping=True,
        connect_args=connect_args,
    )

    if settings.database_url.startswith("sqlite:"):

        @event.listens_for(engine, "connect")
        def _set_sqlite_pragmas(dbapi_connection: Any, _: Any) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA busy_timeout=30000")
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA synchronous=NORMAL")
            cursor.close()

    return engine


def session_factory(settings: Settings | None = None) -> sessionmaker[Session]:
    return sessionmaker(bind=create_db_engine(settings), expire_on_commit=False, autoflush=False)


@contextmanager
def session_scope(settings: Settings | None = None) -> Iterator[Session]:
    factory = session_factory(settings)
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def _migration_config(settings: Settings) -> Config:
    config = Config()
    migration_resource = files("librarian").joinpath("migrations")
    with as_file(migration_resource) as migration_path:
        config.set_main_option("script_location", str(migration_path))
    config.set_main_option("sqlalchemy.url", settings.database_url)
    return config


def _upgrade_is_pending(settings: Settings, revision: str) -> bool:
    current = current_revision(settings)
    scripts = ScriptDirectory.from_config(_migration_config(settings))
    targets = (
        set(scripts.get_heads())
        if revision == "head"
        else {scripts.get_revision(revision).revision}
    )
    return current not in targets


def upgrade_database(
    settings: Settings | None = None, revision: str = "head"
) -> BackupResult | None:
    settings = settings or Settings.from_env()
    ensure_database_parent(settings)
    path = settings.database_path
    had_existing_database = path is not None and path.is_file() and path.stat().st_size > 0
    pending = _upgrade_is_pending(settings, revision)
    if not pending:
        return None
    backup = backup_database(settings) if had_existing_database else None
    command.upgrade(_migration_config(settings), revision)
    return backup


def current_revision(settings: Settings | None = None) -> str | None:
    engine = create_db_engine(settings)
    with engine.connect() as connection:
        context = MigrationContext.configure(connection)
        return context.get_current_revision()


def table_names(settings: Settings | None = None) -> list[str]:
    return sorted(inspect(create_db_engine(settings)).get_table_names())


def database_summary(settings: Settings | None = None) -> dict[str, Any]:
    settings = settings or Settings.from_env()
    path = settings.database_path
    summary: dict[str, Any] = {
        "database_url": settings.database_url,
        "database_path": str(path) if path else None,
        "exists": path.exists() if path else True,
        "size_bytes": path.stat().st_size if path and path.exists() else 0,
        "revision": None,
        "tables": [],
        "counts": {},
    }
    try:
        summary["revision"] = current_revision(settings)
        summary["tables"] = table_names(settings)
        if "library_items" in summary["tables"]:
            with session_scope(settings) as session:
                summary["counts"] = {
                    "library_items": session.scalar(select(func.count()).select_from(LibraryItem))
                    or 0,
                    "candidates": session.scalar(select(func.count()).select_from(Candidate)) or 0,
                    "embeddings": session.scalar(select(func.count()).select_from(Embedding)) or 0,
                    "external_ratings": session.scalar(
                        select(func.count()).select_from(ExternalRating)
                    )
                    or 0,
                    "recommendation_runs": session.scalar(
                        select(func.count()).select_from(RecommendationRun)
                    )
                    or 0,
                    "recommendations": session.scalar(
                        select(func.count()).select_from(Recommendation)
                    )
                    or 0,
                }
    except Exception as exc:  # health reporting must not bring down the web app
        summary["error"] = str(exc)
    return summary


def connection_revision(connection: Connection) -> str | None:
    return MigrationContext.configure(connection).get_current_revision()
