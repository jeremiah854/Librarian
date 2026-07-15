from pathlib import Path

from librarian.settings import Settings


def test_settings_are_read_when_requested(monkeypatch) -> None:
    monkeypatch.setenv("PLEX_URL", "http://plex:32400/")
    monkeypatch.setenv("PLEX_TOKEN", "secret")
    monkeypatch.setenv("OUTPUT_DIR", "/tmp/librarian-output")
    monkeypatch.setenv("INCLUDE_EPISODES", "yes")

    settings = Settings.from_env()

    assert settings.plex_url == "http://plex:32400"
    assert settings.plex_token == "secret"
    assert settings.output_dir == Path("/tmp/librarian-output")
    assert settings.include_episodes is True


def test_export_validation_reports_missing_values(monkeypatch) -> None:
    monkeypatch.delenv("PLEX_URL", raising=False)
    monkeypatch.delenv("PLEX_TOKEN", raising=False)

    assert Settings.from_env().validate_for_export() == [
        "PLEX_URL is not configured",
        "PLEX_TOKEN is not configured",
    ]
