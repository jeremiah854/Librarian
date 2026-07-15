from __future__ import annotations

import logging
import subprocess
import sys
from pathlib import Path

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


def refresh_all(settings: Settings | None = None) -> int:
    settings = settings or Settings.from_env()
    export_code = export_library(settings)
    if export_code != 0:
        return export_code
    return analyze_library(settings)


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
