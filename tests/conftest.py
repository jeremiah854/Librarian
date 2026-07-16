from __future__ import annotations

from pathlib import Path

import pytest

from librarian.settings import Settings


@pytest.fixture
def configured_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    config = tmp_path / "config"
    output = tmp_path / "output"
    config.mkdir()
    output.mkdir()
    monkeypatch.setenv("CONFIG_DIR", str(config))
    monkeypatch.setenv("OUTPUT_DIR", str(output))
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{config / 'librarian.db'}")
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path / "backups"))
    monkeypatch.setenv("PLEX_URL", "http://plex:32400")
    monkeypatch.setenv("PLEX_TOKEN", "plex-token")
    monkeypatch.setenv("TMDB_ACCESS_TOKEN", "tmdb-token")
    monkeypatch.setenv("LLM_ENABLED", "true")
    monkeypatch.setenv("EMBEDDINGS_ENABLED", "true")
    monkeypatch.setenv("LLM_MODEL", "llama-test")
    monkeypatch.setenv("EMBEDDING_MODEL", "embedding-test")
    monkeypatch.setenv("RECOMMENDATION_RESULT_COUNT", "5")
    monkeypatch.setenv("RECOMMENDATION_EVIDENCE_COUNT", "3")
    return Settings.from_env()
