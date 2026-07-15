from __future__ import annotations

import argparse
import os
from pathlib import Path

from . import __version__
from .runner import analyze_library, export_library, refresh_all
from .settings import Settings


def _doctor() -> int:
    settings = Settings.from_env()
    errors = settings.validate_for_export()
    settings.output_dir.mkdir(parents=True, exist_ok=True)
    writable = os.access(settings.output_dir, os.W_OK)
    print(f"Plex Librarian {__version__}")
    print(f"PLEX_URL: {'configured' if settings.plex_url else 'missing'}")
    print(f"PLEX_TOKEN: {'configured' if settings.plex_token else 'missing'}")
    print(f"OUTPUT_DIR: {settings.output_dir} ({'writable' if writable else 'not writable'})")
    print(f"movies.csv: {(settings.output_dir / 'movies.csv').exists()}")
    if not writable:
        errors.append(f"{settings.output_dir} is not writable")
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
    commands.add_parser("analyze", help="Analyze an existing movies.csv export.")
    commands.add_parser("refresh", help="Export from Plex and analyze the result.")
    commands.add_parser("doctor", help="Check configuration and output permissions.")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    if args.command == "serve":
        from .web import run_web

        run_web()
        return 0
    if args.command == "export":
        return export_library()
    if args.command == "analyze":
        return analyze_library()
    if args.command == "refresh":
        return refresh_all()
    if args.command == "doctor":
        return _doctor()
    return 2
