from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _bool_env(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _int_env(name: str, default: int) -> int:
    value = os.getenv(name)
    if value is None or not value.strip():
        return default
    try:
        return int(value)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer, not {value!r}") from exc


@dataclass(frozen=True, slots=True)
class Settings:
    plex_url: str
    plex_token: str
    plex_libraries: str
    include_episodes: bool
    plex_timeout: int
    output_dir: Path
    config_dir: Path
    host: str
    port: int
    log_level: str

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            plex_url=os.getenv("PLEX_URL", "").strip().rstrip("/"),
            plex_token=os.getenv("PLEX_TOKEN", "").strip(),
            plex_libraries=os.getenv("PLEX_LIBRARIES", "").strip(),
            include_episodes=_bool_env("INCLUDE_EPISODES", False),
            plex_timeout=_int_env("PLEX_TIMEOUT", 60),
            output_dir=Path(os.getenv("OUTPUT_DIR", "/output")),
            config_dir=Path(os.getenv("CONFIG_DIR", "/config")),
            host=os.getenv("LIBRARIAN_HOST", "0.0.0.0"),
            port=_int_env("LIBRARIAN_PORT", 8787),
            log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
        )

    def validate_for_export(self) -> list[str]:
        errors: list[str] = []
        if not self.plex_url:
            errors.append("PLEX_URL is not configured")
        if not self.plex_token:
            errors.append("PLEX_TOKEN is not configured")
        return errors
