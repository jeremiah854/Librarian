from __future__ import annotations

import argparse
import json
import os
from dataclasses import asdict
from pathlib import Path

from . import __version__
from .database_safety import (
    BackupError,
    DatabaseSafetyError,
    UnsupportedDatabaseError,
    backup_database,
    integrity_check,
)
from .db import database_summary, upgrade_database
from .embeddings import generate_embeddings
from .embeddings import stats_to_json as embedding_stats_json
from .enrichment import (
    enrich_library_with_tmdb,
    generate_tmdb_candidates,
)
from .enrichment import (
    stats_to_json as enrichment_stats_json,
)
from .importer import import_export_directory
from .importer import stats_json as import_stats_json
from .providers.ollama import OllamaClient
from .recommendations import run_recommendations
from .recommendations import stats_to_json as recommendation_stats_json
from .runner import analyze_library, export_library, intelligence_pipeline, refresh_all
from .settings import Settings


def _doctor() -> int:
    settings = Settings.from_env()
    errors = settings.validate_for_export()
    settings.output_dir.mkdir(parents=True, exist_ok=True)
    settings.config_dir.mkdir(parents=True, exist_ok=True)
    output_writable = os.access(settings.output_dir, os.W_OK)
    config_writable = os.access(settings.config_dir, os.W_OK)
    print(f"Plex Librarian {__version__}")
    print(f"PLEX_URL: {'configured' if settings.plex_url else 'missing'}")
    print(f"PLEX_TOKEN: {'configured' if settings.plex_token else 'missing'}")
    print(f"TMDB_ACCESS_TOKEN: {'configured' if settings.tmdb_access_token else 'missing'}")
    print(
        f"OUTPUT_DIR: {settings.output_dir} ({'writable' if output_writable else 'not writable'})"
    )
    print(
        f"CONFIG_DIR: {settings.config_dir} ({'writable' if config_writable else 'not writable'})"
    )
    print(json.dumps(database_summary(settings), indent=2, default=str))
    if settings.llm_enabled or settings.embedding_enabled:
        try:
            with OllamaClient(settings.llm_base_url, timeout=10) as client:
                tags = client.tags().get("models", [])
            names = [str(model.get("name")) for model in tags if model.get("name")]
            print(f"Ollama: reachable ({', '.join(names) if names else 'no models'})")
        except Exception as exc:
            print(f"Ollama: unavailable ({exc})")
            errors.append("Ollama is unavailable")
    if not output_writable:
        errors.append(f"{settings.output_dir} is not writable")
    if not config_writable:
        errors.append(f"{settings.config_dir} is not writable")
    if errors:
        for error in errors:
            print(f"ERROR: {error}")
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="librarian",
        description="Plex collection intelligence and recommendation reporting.",
    )
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("serve", help="Run the web dashboard.")
    commands.add_parser("export", help="Export metadata from Plex.")
    commands.add_parser("analyze", help="Run the legacy Phase 2 report.")
    commands.add_parser("refresh", help="Export, import into SQLite, and analyze.")
    commands.add_parser("doctor", help="Check Plex, SQLite, paths, and Ollama.")

    db = commands.add_parser("db", help="Manage the SQLite database.")
    db_commands = db.add_subparsers(dest="db_command", required=True)
    db_commands.add_parser("upgrade", help="Apply all Alembic migrations.")
    db_commands.add_parser("status", help="Show database revision and counts.")
    db_commands.add_parser("integrity-check", help="Check SQLite database integrity.")
    db_commands.add_parser("backup", help="Create a safe online SQLite backup.")

    importer = commands.add_parser("import-sql", help="Import Phase 1 CSV files into SQLite.")
    importer.add_argument("--input", type=Path, default=None)

    enrich = commands.add_parser("enrich", help="Resolve and cache TMDb metadata.")
    enrich.add_argument("--limit", type=int, default=0)
    enrich.add_argument("--force", action="store_true")

    candidates = commands.add_parser("candidates", help="Generate dynamic TMDb candidates.")
    candidates.add_argument("--seeds", type=int, default=None)
    candidates.add_argument("--limit", type=int, default=None)
    candidates.add_argument("--pages", type=int, default=1)

    embed = commands.add_parser("embed", help="Generate local semantic embeddings.")
    embed.add_argument("--limit", type=int, default=0)
    mode = embed.add_mutually_exclusive_group()
    mode.add_argument("--library-only", action="store_true")
    mode.add_argument("--candidates-only", action="store_true")

    recommend = commands.add_parser("recommend", help="Score and LLM-rerank candidates.")
    recommend.add_argument("--limit", type=int, default=None)

    commands.add_parser(
        "intelligence",
        help="Run TMDb enrichment, candidate generation, embeddings, and recommendations.",
    )
    return parser


def main() -> int:
    args = build_parser().parse_args()
    settings = Settings.from_env()
    if args.command == "serve":
        from .web import run_web

        run_web()
        return 0
    if args.command == "export":
        return export_library(settings)
    if args.command == "analyze":
        return analyze_library(settings)
    if args.command == "refresh":
        return refresh_all(settings)
    if args.command == "doctor":
        return _doctor()
    if args.command == "db":
        if args.db_command == "upgrade":
            try:
                upgrade_database(settings)
            except UnsupportedDatabaseError as exc:
                print(json.dumps({"ok": False, "error": str(exc)}))
                return 2
            except BackupError as exc:
                print(json.dumps({"ok": False, "error": str(exc)}))
                return 1
            print(json.dumps(database_summary(settings), indent=2, default=str))
            return 0
        if args.db_command == "status":
            print(json.dumps(database_summary(settings), indent=2, default=str))
            return 0
        if args.db_command == "integrity-check":
            try:
                result = integrity_check(settings)
            except DatabaseSafetyError as exc:
                print(json.dumps({"ok": False, "error": str(exc)}))
                return 2
            print(json.dumps(asdict(result), indent=2))
            return 0 if result.ok else 1
        if args.db_command == "backup":
            try:
                result = backup_database(settings)
            except UnsupportedDatabaseError as exc:
                print(json.dumps({"ok": False, "error": str(exc)}))
                return 2
            except BackupError as exc:
                print(json.dumps({"ok": False, "error": str(exc)}))
                return 1
            print(json.dumps(asdict(result), indent=2))
            return 0
    if args.command == "import-sql":
        print(
            import_stats_json(import_export_directory(args.input or settings.output_dir, settings))
        )
        return 0
    if args.command == "enrich":
        print(
            enrichment_stats_json(
                enrich_library_with_tmdb(settings, limit=args.limit, force=args.force)
            )
        )
        return 0
    if args.command == "candidates":
        print(
            enrichment_stats_json(
                generate_tmdb_candidates(
                    settings,
                    seed_count=args.seeds,
                    candidate_count=args.limit,
                    pages=args.pages,
                )
            )
        )
        return 0
    if args.command == "embed":
        print(
            embedding_stats_json(
                generate_embeddings(
                    settings,
                    include_library=not args.candidates_only,
                    include_candidates=not args.library_only,
                    limit=args.limit,
                )
            )
        )
        return 0
    if args.command == "recommend":
        print(recommendation_stats_json(run_recommendations(settings, result_count=args.limit)))
        return 0
    if args.command == "intelligence":
        return intelligence_pipeline(settings)
    return 2
