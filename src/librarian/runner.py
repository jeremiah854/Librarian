from __future__ import annotations

import json
import logging
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path

from .db import database_summary, upgrade_database
from .embeddings import generate_embeddings
from .enrichment import enrich_library_with_tmdb, generate_tmdb_candidates
from .importer import import_export_directory
from .recommendations import run_recommendations
from .settings import Settings

LOG = logging.getLogger(__name__)


def _run_module(module: str, arguments: list[str]) -> int:
    command = [sys.executable, "-m", module, *arguments]
    LOG.info("Running: %s", " ".join(command))
    completed = subprocess.run(command, check=False)
    return completed.returncode


def export_library(settings: Settings | None = None) -> int:
    settings = settings or Settings.from_env()
    errors = settings.validate_for_export()
    if errors:
        for error in errors:
            LOG.error(error)
        return 2

    settings.output_dir.mkdir(parents=True, exist_ok=True)
    arguments = ["--output", str(settings.output_dir)]
    if settings.plex_libraries:
        arguments.extend(["--libraries", settings.plex_libraries])
    if settings.include_episodes:
        arguments.append("--include-episodes")
    if settings.log_level == "DEBUG":
        arguments.append("--verbose")
    return _run_module("librarian.exporter_legacy", arguments)


def analyze_library(settings: Settings | None = None) -> int:
    settings = settings or Settings.from_env()
    settings.output_dir.mkdir(parents=True, exist_ok=True)
    movie_file = settings.output_dir / "movies.csv"
    if not movie_file.exists():
        LOG.error("Cannot analyze: %s does not exist", movie_file)
        return 2
    return _run_module(
        "librarian.analyzer_legacy",
        ["--input", str(settings.output_dir), "--output", str(settings.output_dir)],
    )


def import_database(settings: Settings | None = None, input_dir: Path | None = None) -> int:
    settings = settings or Settings.from_env()
    input_dir = input_dir or settings.output_dir
    if not (input_dir / "movies.csv").exists():
        LOG.error("Cannot import: %s does not exist", input_dir / "movies.csv")
        return 2
    stats = import_export_directory(input_dir, settings)
    LOG.info("SQL import: %s", json.dumps(asdict(stats), default=str))
    return 0


def enrich_tmdb(settings: Settings | None = None) -> int:
    settings = settings or Settings.from_env()
    stats = enrich_library_with_tmdb(settings)
    LOG.info("TMDb enrichment: %s", stats)
    return 0


def build_candidates(settings: Settings | None = None) -> int:
    settings = settings or Settings.from_env()
    stats = generate_tmdb_candidates(settings)
    LOG.info("TMDb candidates: %s", stats)
    return 0


def embed_library(settings: Settings | None = None) -> int:
    settings = settings or Settings.from_env()
    stats = generate_embeddings(settings)
    LOG.info("Embeddings: %s", stats)
    return 0


def recommend_library(settings: Settings | None = None) -> int:
    settings = settings or Settings.from_env()
    stats = run_recommendations(settings)
    LOG.info("Recommendations: %s", stats)
    return 0


def refresh_all(settings: Settings | None = None) -> int:
    settings = settings or Settings.from_env()
    export_code = export_library(settings)
    if export_code != 0:
        return export_code
    import_code = import_database(settings)
    if import_code != 0:
        return import_code
    return analyze_library(settings)


def intelligence_pipeline(settings: Settings | None = None) -> int:
    settings = settings or Settings.from_env()
    upgrade_database(settings)
    summary = database_summary(settings)
    if int(summary.get("counts", {}).get("library_items", 0)) == 0:
        import_code = import_database(settings)
        if import_code != 0:
            return import_code
    for operation in (enrich_tmdb, build_candidates, embed_library, recommend_library):
        code = operation(settings)
        if code != 0:
            return code
    return 0


def output_files(settings: Settings | None = None) -> list[dict[str, object]]:
    settings = settings or Settings.from_env()
    if not settings.output_dir.exists():
        return []
    results: list[dict[str, object]] = []
    for path in sorted(settings.output_dir.iterdir()):
        if path.is_file():
            results.append(
                {
                    "name": path.name,
                    "size_bytes": path.stat().st_size,
                    "modified_at": path.stat().st_mtime,
                }
            )
    return results
