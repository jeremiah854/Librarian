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


def _float_env(name: str, default: float) -> float:
    value = os.getenv(name)
    if value is None or not value.strip():
        return default
    try:
        return float(value)
    except ValueError as exc:
        raise ValueError(f"{name} must be numeric, not {value!r}") from exc


@dataclass(frozen=True, slots=True)
class Settings:
    plex_url: str
    plex_token: str
    plex_libraries: str
    include_episodes: bool
    plex_timeout: int
    output_dir: Path
    config_dir: Path
    database_url: str
    host: str
    port: int
    log_level: str
    tmdb_access_token: str
    tmdb_language: str
    tmdb_region: str
    tmdb_timeout: int
    provider_cache_days: int
    llm_enabled: bool
    llm_base_url: str
    llm_model: str
    llm_context_length: int
    llm_temperature: float
    llm_timeout: int
    embedding_enabled: bool
    embedding_base_url: str
    embedding_model: str
    embedding_batch_size: int
    recommendation_seed_count: int
    recommendation_candidate_count: int
    recommendation_result_count: int
    recommendation_evidence_count: int

    @classmethod
    def from_env(cls) -> Settings:
        config_dir = Path(os.getenv("CONFIG_DIR", "/config"))
        default_db = config_dir / "librarian.db"
        return cls(
            plex_url=os.getenv("PLEX_URL", "").strip().rstrip("/"),
            plex_token=os.getenv("PLEX_TOKEN", "").strip(),
            plex_libraries=os.getenv("PLEX_LIBRARIES", "").strip(),
            include_episodes=_bool_env("INCLUDE_EPISODES", False),
            plex_timeout=_int_env("PLEX_TIMEOUT", 60),
            output_dir=Path(os.getenv("OUTPUT_DIR", "/output")),
            config_dir=config_dir,
            database_url=os.getenv("DATABASE_URL", f"sqlite:///{default_db}"),
            host=os.getenv("LIBRARIAN_HOST", "0.0.0.0"),
            port=_int_env("LIBRARIAN_PORT", 8787),
            log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
            tmdb_access_token=os.getenv("TMDB_ACCESS_TOKEN", "").strip(),
            tmdb_language=os.getenv("TMDB_LANGUAGE", "en-US").strip(),
            tmdb_region=os.getenv("TMDB_REGION", "US").strip(),
            tmdb_timeout=_int_env("TMDB_TIMEOUT", 30),
            provider_cache_days=_int_env("PROVIDER_CACHE_DAYS", 30),
            llm_enabled=_bool_env("LLM_ENABLED", True),
            llm_base_url=os.getenv("LLM_BASE_URL", "http://ollama:11434").rstrip("/"),
            llm_model=os.getenv(
                "LLM_MODEL", "llama3.2:3b-instruct-q4_K_M"
            ).strip(),
            llm_context_length=_int_env("LLM_CONTEXT_LENGTH", 4096),
            llm_temperature=_float_env("LLM_TEMPERATURE", 0.0),
            llm_timeout=_int_env("LLM_TIMEOUT_SECONDS", 300),
            embedding_enabled=_bool_env("EMBEDDINGS_ENABLED", True),
            embedding_base_url=os.getenv(
                "EMBEDDING_BASE_URL", "http://ollama:11434"
            ).rstrip("/"),
            embedding_model=os.getenv("EMBEDDING_MODEL", "embeddinggemma").strip(),
            embedding_batch_size=_int_env("EMBEDDING_BATCH_SIZE", 16),
            recommendation_seed_count=_int_env("RECOMMENDATION_SEED_COUNT", 30),
            recommendation_candidate_count=_int_env(
                "RECOMMENDATION_CANDIDATE_COUNT", 100
            ),
            recommendation_result_count=_int_env("RECOMMENDATION_RESULT_COUNT", 25),
            recommendation_evidence_count=_int_env(
                "RECOMMENDATION_EVIDENCE_COUNT", 3
            ),
        )

    @property
    def database_path(self) -> Path | None:
        prefix = "sqlite:///"
        if not self.database_url.startswith(prefix):
            return None
        return Path(self.database_url.removeprefix(prefix))

    def validate_for_export(self) -> list[str]:
        errors: list[str] = []
        if not self.plex_url:
            errors.append("PLEX_URL is not configured")
        if not self.plex_token:
            errors.append("PLEX_TOKEN is not configured")
        return errors

    def validate_for_tmdb(self) -> list[str]:
        return [] if self.tmdb_access_token else ["TMDB_ACCESS_TOKEN is not configured"]
