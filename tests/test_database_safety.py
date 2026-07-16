from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from librarian import cli, database_safety, db
from librarian.database_safety import (
    BackupError,
    IntegrityCheckResult,
    backup_database,
    integrity_check,
)
from librarian.db import current_revision, upgrade_database


def test_successful_backup_contains_data_and_metadata(configured_settings) -> None:
    upgrade_database(configured_settings)
    source = configured_settings.database_path
    assert source is not None
    with sqlite3.connect(source) as connection:
        connection.execute("INSERT INTO genres (name) VALUES ('Drama')")
        connection.commit()

    result = backup_database(configured_settings)
    backup_path = Path(result.backup_path)
    metadata_path = Path(result.metadata_path)

    assert backup_path.parent == configured_settings.backup_dir
    assert metadata_path.is_file()
    with sqlite3.connect(backup_path) as connection:
        assert connection.execute("SELECT name FROM genres").fetchone() == ("Drama",)
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone() == (
            "0002",
        )
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    assert metadata["created_at"].endswith("Z")
    assert metadata["schema_revision"] == "0002"
    assert metadata["source_database"] == str(source)


def test_failed_backup_leaves_no_final_or_temporary_files(
    configured_settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    upgrade_database(configured_settings)

    def fail_connect(*args, **kwargs) -> None:
        raise sqlite3.OperationalError("simulated backup failure")

    monkeypatch.setattr(database_safety.sqlite3, "connect", fail_connect)
    with pytest.raises(BackupError, match="simulated backup failure"):
        backup_database(configured_settings)

    assert not configured_settings.backup_dir.exists() or not list(
        configured_settings.backup_dir.iterdir()
    )


def test_integrity_check_success(configured_settings) -> None:
    upgrade_database(configured_settings)

    result = integrity_check(configured_settings)

    assert result.ok is True
    assert result.messages == ["ok"]


def test_integrity_check_failure_returns_cli_exit_one(
    configured_settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(
        cli,
        "integrity_check",
        lambda settings: IntegrityCheckResult(False, str(settings.database_path), ["bad page"]),
    )
    monkeypatch.setattr("sys.argv", ["librarian", "db", "integrity-check"])

    assert cli.main() == 1
    assert json.loads(capsys.readouterr().out)["messages"] == ["bad page"]


def test_migration_backs_up_previous_revision(configured_settings) -> None:
    upgrade_database(configured_settings, "0001")

    result = upgrade_database(configured_settings)

    assert result is not None
    assert result.schema_revision == "0001"
    assert current_revision(configured_settings) == "0002"
    with sqlite3.connect(result.backup_path) as connection:
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone() == (
            "0001",
        )
    assert configured_settings.database_path is not None


def test_migration_does_not_run_when_backup_fails(
    configured_settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    upgrade_database(configured_settings, "0001")
    called = False

    def fail_backup(*args, **kwargs):
        raise BackupError("simulated failure")

    def record_upgrade(*args, **kwargs):
        nonlocal called
        called = True

    monkeypatch.setattr(db, "backup_database", fail_backup)
    monkeypatch.setattr(db.command, "upgrade", record_upgrade)

    with pytest.raises(BackupError, match="simulated failure"):
        upgrade_database(configured_settings)
    assert called is False
    assert current_revision(configured_settings) == "0001"


def test_current_database_does_not_create_redundant_backup(configured_settings) -> None:
    upgrade_database(configured_settings)

    assert upgrade_database(configured_settings) is None
    assert not configured_settings.backup_dir.exists()


def test_new_database_upgrade_does_not_create_empty_backup(configured_settings) -> None:
    assert configured_settings.database_path is not None
    assert not configured_settings.database_path.exists()

    assert upgrade_database(configured_settings) is None
    assert current_revision(configured_settings) == "0002"
    assert not configured_settings.backup_dir.exists()
