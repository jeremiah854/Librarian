#!/usr/bin/env python3
"""
Librarian: read-only Plex library metadata exporter.

Exports:
  - movies.csv
  - shows.csv
  - episodes.csv (optional)
  - collections.csv
  - library_summary.json
  - library_report.html

Configuration is read from environment variables or a .env file.
"""

from __future__ import annotations

import argparse
import csv
import html
import json
import logging
import os
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Sequence

from dotenv import load_dotenv
from plexapi.server import PlexServer
from plexapi.exceptions import NotFound, Unauthorized


APP_VERSION = "0.1.0"
LOG = logging.getLogger("librarian")


MOVIE_FIELDS = [
    "library", "rating_key", "title", "sort_title", "original_title", "year",
    "edition", "content_rating", "studio", "tagline", "summary", "duration_minutes",
    "critic_rating", "audience_rating", "user_rating", "view_count", "last_viewed_at",
    "added_at", "updated_at", "originally_available_at", "genres", "collections",
    "directors", "writers", "actors", "countries", "labels", "guids",
    "tmdb_id", "imdb_id", "plex_guid", "media_count", "edition_count",
    "video_resolutions", "video_codecs", "video_dynamic_ranges", "containers",
    "bitrates_kbps", "audio_codecs", "audio_channels", "audio_channel_layouts",
    "file_count", "total_size_bytes", "total_size_gb", "file_paths",
]

SHOW_FIELDS = [
    "library", "rating_key", "title", "sort_title", "original_title", "year",
    "content_rating", "studio", "summary", "critic_rating", "audience_rating",
    "user_rating", "viewed_episode_count", "episode_count", "unviewed_episode_count",
    "last_viewed_at", "added_at", "updated_at", "originally_available_at",
    "genres", "collections", "actors", "countries", "labels", "guids",
    "tmdb_id", "imdb_id", "tvdb_id", "plex_guid",
]

EPISODE_FIELDS = [
    "library", "show_title", "season_number", "episode_number", "title",
    "rating_key", "content_rating", "summary", "duration_minutes", "rating",
    "audience_rating", "user_rating", "view_count", "last_viewed_at", "added_at",
    "updated_at", "originally_available_at", "directors", "writers", "actors",
    "guids", "tmdb_id", "imdb_id", "tvdb_id", "plex_guid", "video_resolutions",
    "video_codecs", "video_dynamic_ranges", "containers", "bitrates_kbps",
    "audio_codecs", "audio_channels", "audio_channel_layouts", "file_count",
    "total_size_bytes", "total_size_gb", "file_paths",
]

COLLECTION_FIELDS = [
    "library", "rating_key", "title", "subtype", "smart", "child_count",
    "added_at", "updated_at", "summary", "item_titles",
]


def configure_logging(verbose: bool) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def safe_attr(obj: Any, name: str, default: Any = None) -> Any:
    try:
        value = getattr(obj, name, default)
        return default if value is None else value
    except Exception:
        return default


def iso(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.isoformat()
    return str(value)


def join_tags(items: Iterable[Any]) -> str:
    values: list[str] = []
    for item in items or []:
        value = safe_attr(item, "tag", str(item))
        if value:
            values.append(str(value))
    return " | ".join(sorted(set(values), key=str.casefold))


def join_values(values: Iterable[Any]) -> str:
    return " | ".join(sorted({str(v) for v in values if v not in (None, "")}, key=str.casefold))


def guid_data(item: Any) -> dict[str, str]:
    raw_guids: list[str] = []
    main_guid = safe_attr(item, "guid", "")
    if main_guid:
        raw_guids.append(str(main_guid))

    for guid in safe_attr(item, "guids", []) or []:
        guid_id = safe_attr(guid, "id", "")
        if guid_id:
            raw_guids.append(str(guid_id))

    result = {
        "guids": join_values(raw_guids),
        "tmdb_id": "",
        "imdb_id": "",
        "tvdb_id": "",
        "plex_guid": "",
    }
    for guid in raw_guids:
        lowered = guid.lower()
        if lowered.startswith("tmdb://"):
            result["tmdb_id"] = guid.split("://", 1)[1].split("?", 1)[0]
        elif lowered.startswith("imdb://"):
            result["imdb_id"] = guid.split("://", 1)[1].split("?", 1)[0]
        elif lowered.startswith("tvdb://"):
            result["tvdb_id"] = guid.split("://", 1)[1].split("?", 1)[0]
        elif lowered.startswith("plex://"):
            result["plex_guid"] = guid
    return result


def media_data(item: Any) -> dict[str, Any]:
    video_resolutions: list[str] = []
    video_codecs: list[str] = []
    dynamic_ranges: list[str] = []
    containers: list[str] = []
    bitrates: list[int] = []
    audio_codecs: list[str] = []
    audio_channels: list[str] = []
    audio_layouts: list[str] = []
    file_paths: list[str] = []
    total_size = 0
    media_count = 0
    file_count = 0

    for media in safe_attr(item, "media", []) or []:
        media_count += 1
        video_resolutions.append(safe_attr(media, "videoResolution", ""))
        video_codecs.append(safe_attr(media, "videoCodec", ""))
        dynamic_ranges.append(
            safe_attr(media, "videoDynamicRange", "")
            or safe_attr(media, "videoProfile", "")
        )
        containers.append(safe_attr(media, "container", ""))
        bitrate = safe_attr(media, "bitrate", None)
        if isinstance(bitrate, (int, float)):
            bitrates.append(int(bitrate))
        audio_codecs.append(safe_attr(media, "audioCodec", ""))
        channels = safe_attr(media, "audioChannels", "")
        if channels != "":
            audio_channels.append(str(channels))
        audio_layouts.append(
            safe_attr(media, "audioChannelLayout", "")
            or safe_attr(media, "audioProfile", "")
        )

        for part in safe_attr(media, "parts", []) or []:
            file_count += 1
            path = safe_attr(part, "file", "")
            if path:
                file_paths.append(str(path))
            size = safe_attr(part, "size", 0)
            if isinstance(size, (int, float)):
                total_size += int(size)

            # Streams can expose better audio details than the Media wrapper.
            for stream in safe_attr(part, "streams", []) or []:
                stream_type = safe_attr(stream, "streamType", None)
                if stream_type == 1:  # video
                    video_codecs.append(safe_attr(stream, "codec", ""))
                    dynamic_ranges.append(
                        safe_attr(stream, "displayTitle", "")
                        if "HDR" in str(safe_attr(stream, "displayTitle", "")).upper()
                        or "DOLBY VISION" in str(safe_attr(stream, "displayTitle", "")).upper()
                        else ""
                    )
                elif stream_type == 2:  # audio
                    audio_codecs.append(safe_attr(stream, "codec", ""))
                    channel_count = safe_attr(stream, "channels", "")
                    if channel_count != "":
                        audio_channels.append(str(channel_count))
                    audio_layouts.append(
                        safe_attr(stream, "audioChannelLayout", "")
                        or safe_attr(stream, "displayTitle", "")
                    )

    return {
        "media_count": media_count,
        "edition_count": media_count,
        "video_resolutions": join_values(video_resolutions),
        "video_codecs": join_values(video_codecs),
        "video_dynamic_ranges": join_values(dynamic_ranges),
        "containers": join_values(containers),
        "bitrates_kbps": join_values(bitrates),
        "audio_codecs": join_values(audio_codecs),
        "audio_channels": join_values(audio_channels),
        "audio_channel_layouts": join_values(audio_layouts),
        "file_count": file_count,
        "total_size_bytes": total_size,
        "total_size_gb": round(total_size / (1024 ** 3), 3),
        "file_paths": " | ".join(file_paths),
    }


def movie_row(section_title: str, movie: Any) -> dict[str, Any]:
    row = {
        "library": section_title,
        "rating_key": safe_attr(movie, "ratingKey", ""),
        "title": safe_attr(movie, "title", ""),
        "sort_title": safe_attr(movie, "titleSort", ""),
        "original_title": safe_attr(movie, "originalTitle", ""),
        "year": safe_attr(movie, "year", ""),
        "edition": safe_attr(movie, "editionTitle", ""),
        "content_rating": safe_attr(movie, "contentRating", ""),
        "studio": safe_attr(movie, "studio", ""),
        "tagline": safe_attr(movie, "tagline", ""),
        "summary": safe_attr(movie, "summary", ""),
        "duration_minutes": round(safe_attr(movie, "duration", 0) / 60000, 1)
            if safe_attr(movie, "duration", 0) else "",
        "critic_rating": safe_attr(movie, "rating", ""),
        "audience_rating": safe_attr(movie, "audienceRating", ""),
        "user_rating": safe_attr(movie, "userRating", ""),
        "view_count": safe_attr(movie, "viewCount", 0),
        "last_viewed_at": iso(safe_attr(movie, "lastViewedAt", None)),
        "added_at": iso(safe_attr(movie, "addedAt", None)),
        "updated_at": iso(safe_attr(movie, "updatedAt", None)),
        "originally_available_at": iso(safe_attr(movie, "originallyAvailableAt", None)),
        "genres": join_tags(safe_attr(movie, "genres", [])),
        "collections": join_tags(safe_attr(movie, "collections", [])),
        "directors": join_tags(safe_attr(movie, "directors", [])),
        "writers": join_tags(safe_attr(movie, "writers", [])),
        "actors": join_tags(safe_attr(movie, "roles", [])),
        "countries": join_tags(safe_attr(movie, "countries", [])),
        "labels": join_tags(safe_attr(movie, "labels", [])),
    }
    row.update(guid_data(movie))
    row.update(media_data(movie))
    return row


def show_row(section_title: str, show: Any) -> dict[str, Any]:
    row = {
        "library": section_title,
        "rating_key": safe_attr(show, "ratingKey", ""),
        "title": safe_attr(show, "title", ""),
        "sort_title": safe_attr(show, "titleSort", ""),
        "original_title": safe_attr(show, "originalTitle", ""),
        "year": safe_attr(show, "year", ""),
        "content_rating": safe_attr(show, "contentRating", ""),
        "studio": safe_attr(show, "studio", ""),
        "summary": safe_attr(show, "summary", ""),
        "critic_rating": safe_attr(show, "rating", ""),
        "audience_rating": safe_attr(show, "audienceRating", ""),
        "user_rating": safe_attr(show, "userRating", ""),
        "viewed_episode_count": safe_attr(show, "viewedLeafCount", 0),
        "episode_count": safe_attr(show, "leafCount", 0),
        "unviewed_episode_count": safe_attr(show, "unviewedLeafCount", 0),
        "last_viewed_at": iso(safe_attr(show, "lastViewedAt", None)),
        "added_at": iso(safe_attr(show, "addedAt", None)),
        "updated_at": iso(safe_attr(show, "updatedAt", None)),
        "originally_available_at": iso(safe_attr(show, "originallyAvailableAt", None)),
        "genres": join_tags(safe_attr(show, "genres", [])),
        "collections": join_tags(safe_attr(show, "collections", [])),
        "actors": join_tags(safe_attr(show, "roles", [])),
        "countries": join_tags(safe_attr(show, "countries", [])),
        "labels": join_tags(safe_attr(show, "labels", [])),
    }
    row.update(guid_data(show))
    return row


def episode_row(section_title: str, episode: Any) -> dict[str, Any]:
    row = {
        "library": section_title,
        "show_title": safe_attr(episode, "grandparentTitle", ""),
        "season_number": safe_attr(episode, "parentIndex", ""),
        "episode_number": safe_attr(episode, "index", ""),
        "title": safe_attr(episode, "title", ""),
        "rating_key": safe_attr(episode, "ratingKey", ""),
        "content_rating": safe_attr(episode, "contentRating", ""),
        "summary": safe_attr(episode, "summary", ""),
        "duration_minutes": round(safe_attr(episode, "duration", 0) / 60000, 1)
            if safe_attr(episode, "duration", 0) else "",
        "rating": safe_attr(episode, "rating", ""),
        "audience_rating": safe_attr(episode, "audienceRating", ""),
        "user_rating": safe_attr(episode, "userRating", ""),
        "view_count": safe_attr(episode, "viewCount", 0),
        "last_viewed_at": iso(safe_attr(episode, "lastViewedAt", None)),
        "added_at": iso(safe_attr(episode, "addedAt", None)),
        "updated_at": iso(safe_attr(episode, "updatedAt", None)),
        "originally_available_at": iso(safe_attr(episode, "originallyAvailableAt", None)),
        "directors": join_tags(safe_attr(episode, "directors", [])),
        "writers": join_tags(safe_attr(episode, "writers", [])),
        "actors": join_tags(safe_attr(episode, "roles", [])),
    }
    row.update(guid_data(episode))
    row.update(media_data(episode))
    return row


def collection_rows(section: Any) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    try:
        collections = section.collections()
    except Exception as exc:
        LOG.warning("Could not load collections for %s: %s", section.title, exc)
        return rows

    for collection in collections:
        titles: list[str] = []
        try:
            titles = [safe_attr(item, "title", "") for item in collection.items()]
        except Exception:
            pass
        rows.append({
            "library": section.title,
            "rating_key": safe_attr(collection, "ratingKey", ""),
            "title": safe_attr(collection, "title", ""),
            "subtype": safe_attr(collection, "subtype", ""),
            "smart": safe_attr(collection, "smart", False),
            "child_count": safe_attr(collection, "childCount", len(titles)),
            "added_at": iso(safe_attr(collection, "addedAt", None)),
            "updated_at": iso(safe_attr(collection, "updatedAt", None)),
            "summary": safe_attr(collection, "summary", ""),
            "item_titles": " | ".join(titles),
        })
    return rows


def write_csv(path: Path, rows: Sequence[dict[str, Any]], fields: Sequence[str]) -> None:
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    LOG.info("Wrote %s rows to %s", len(rows), path)


def split_pipe(value: str) -> list[str]:
    return [v.strip() for v in (value or "").split("|") if v.strip()]


def top_values(rows: Sequence[dict[str, Any]], field: str, limit: int = 20) -> list[tuple[str, int]]:
    counts: Counter[str] = Counter()
    for row in rows:
        counts.update(split_pipe(str(row.get(field, ""))))
    return counts.most_common(limit)


def decade(year: Any) -> str:
    try:
        y = int(year)
        return f"{(y // 10) * 10}s"
    except (TypeError, ValueError):
        return "Unknown"


def build_summary(
    plex_name: str,
    movies: Sequence[dict[str, Any]],
    shows: Sequence[dict[str, Any]],
    episodes: Sequence[dict[str, Any]],
    collections: Sequence[dict[str, Any]],
) -> dict[str, Any]:
    watched_movies = sum(1 for row in movies if int(row.get("view_count") or 0) > 0)
    movie_size = sum(int(row.get("total_size_bytes") or 0) for row in movies)
    resolutions = Counter()
    decades = Counter()
    for row in movies:
        resolutions.update(split_pipe(str(row.get("video_resolutions", ""))))
        decades[decade(row.get("year"))] += 1

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "librarian_version": APP_VERSION,
        "plex_server": plex_name,
        "counts": {
            "movies": len(movies),
            "watched_movies": watched_movies,
            "unwatched_movies": len(movies) - watched_movies,
            "shows": len(shows),
            "episodes_exported": len(episodes),
            "collections": len(collections),
        },
        "storage": {
            "movie_bytes": movie_size,
            "movie_gib": round(movie_size / (1024 ** 3), 2),
            "movie_tib": round(movie_size / (1024 ** 4), 2),
        },
        "top_genres": top_values(movies, "genres"),
        "top_directors": top_values(movies, "directors"),
        "top_actors": top_values(movies, "actors"),
        "top_studios": top_values(movies, "studio"),
        "top_collections": top_values(movies, "collections"),
        "movie_decades": decades.most_common(),
        "movie_resolutions": resolutions.most_common(),
        "most_rewatched_movies": [
            {
                "title": row.get("title"),
                "year": row.get("year"),
                "view_count": int(row.get("view_count") or 0),
                "last_viewed_at": row.get("last_viewed_at"),
            }
            for row in sorted(
                movies,
                key=lambda r: int(r.get("view_count") or 0),
                reverse=True,
            )[:25]
            if int(row.get("view_count") or 0) > 0
        ],
        "oldest_unwatched_additions": [
            {
                "title": row.get("title"),
                "year": row.get("year"),
                "added_at": row.get("added_at"),
            }
            for row in sorted(
                (r for r in movies if int(r.get("view_count") or 0) == 0),
                key=lambda r: str(r.get("added_at") or "9999"),
            )[:25]
        ],
    }


def render_table(title: str, rows: Sequence[Sequence[Any]], headers: Sequence[str]) -> str:
    head = "".join(f"<th>{html.escape(str(h))}</th>" for h in headers)
    body = []
    for row in rows:
        cells = "".join(f"<td>{html.escape(str(cell if cell is not None else ''))}</td>" for cell in row)
        body.append(f"<tr>{cells}</tr>")
    return f"<section><h2>{html.escape(title)}</h2><table><thead><tr>{head}</tr></thead><tbody>{''.join(body)}</tbody></table></section>"


def build_html(summary: dict[str, Any]) -> str:
    counts = summary["counts"]
    cards = [
        ("Movies", counts["movies"]),
        ("Watched movies", counts["watched_movies"]),
        ("Unwatched movies", counts["unwatched_movies"]),
        ("Shows", counts["shows"]),
        ("Collections", counts["collections"]),
        ("Movie storage", f'{summary["storage"]["movie_tib"]} TiB'),
    ]
    card_html = "".join(
        f'<div class="card"><div class="value">{html.escape(str(value))}</div>'
        f'<div class="label">{html.escape(label)}</div></div>'
        for label, value in cards
    )

    sections = [
        render_table("Movie decades", summary["movie_decades"], ["Decade", "Titles"]),
        render_table("Top genres", summary["top_genres"], ["Genre", "Titles"]),
        render_table("Top directors", summary["top_directors"], ["Director", "Titles"]),
        render_table("Top actors", summary["top_actors"], ["Actor", "Titles"]),
        render_table("Video resolutions", summary["movie_resolutions"], ["Resolution", "Titles"]),
        render_table(
            "Most rewatched movies",
            [
                (r["title"], r["year"], r["view_count"], r["last_viewed_at"])
                for r in summary["most_rewatched_movies"]
            ],
            ["Title", "Year", "Plays", "Last viewed"],
        ),
        render_table(
            "Oldest unwatched additions",
            [
                (r["title"], r["year"], r["added_at"])
                for r in summary["oldest_unwatched_additions"]
            ],
            ["Title", "Year", "Added"],
        ),
    ]

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Librarian report — {html.escape(summary["plex_server"])}</title>
<style>
:root {{ color-scheme: light dark; }}
body {{ font-family: system-ui, sans-serif; max-width: 1400px; margin: 0 auto; padding: 2rem; line-height: 1.45; }}
header {{ margin-bottom: 2rem; }}
.muted {{ opacity: .72; }}
.cards {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 1rem; margin: 1.5rem 0 2.5rem; }}
.card {{ border: 1px solid rgba(127,127,127,.35); border-radius: 10px; padding: 1rem; }}
.value {{ font-size: 1.8rem; font-weight: 700; }}
.label {{ opacity: .72; }}
section {{ margin: 2.5rem 0; overflow-x: auto; }}
table {{ width: 100%; border-collapse: collapse; }}
th, td {{ padding: .55rem .7rem; border-bottom: 1px solid rgba(127,127,127,.3); text-align: left; vertical-align: top; }}
th {{ position: sticky; top: 0; }}
</style>
</head>
<body>
<header>
<h1>Librarian: {html.escape(summary["plex_server"])}</h1>
<p class="muted">Generated {html.escape(summary["generated_at"])} · version {APP_VERSION}</p>
</header>
<div class="cards">{card_html}</div>
{''.join(sections)}
</body>
</html>
"""


def connect(base_url: str, token: str, timeout: int) -> PlexServer:
    LOG.info("Connecting to Plex at %s", base_url)
    return PlexServer(base_url, token, timeout=timeout)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Export Plex metadata to CSV and HTML.")
    parser.add_argument("--output", default=os.getenv("OUTPUT_DIR", "./output"))
    parser.add_argument(
        "--libraries",
        default=os.getenv("PLEX_LIBRARIES", ""),
        help="Comma-separated library names. Blank exports all movie/show libraries.",
    )
    parser.add_argument(
        "--include-episodes",
        action="store_true",
        default=os.getenv("INCLUDE_EPISODES", "false").lower() in {"1", "true", "yes"},
        help="Export every episode. This can be slow for a large TV library.",
    )
    parser.add_argument(
        "--no-media-details",
        action="store_true",
        help="Reserved for future use; currently media details are always exported.",
    )
    parser.add_argument("--verbose", action="store_true")
    return parser.parse_args()


def main() -> int:
    load_dotenv()
    args = parse_args()
    configure_logging(args.verbose)

    base_url = os.getenv("PLEX_URL", "").strip().rstrip("/")
    token = os.getenv("PLEX_TOKEN", "").strip()
    timeout = int(os.getenv("PLEX_TIMEOUT", "60"))

    if not base_url or not token:
        LOG.error("PLEX_URL and PLEX_TOKEN must be set in .env or environment variables.")
        return 2

    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)

    requested = {name.strip().casefold() for name in args.libraries.split(",") if name.strip()}

    try:
        plex = connect(base_url, token, timeout)
        sections = plex.library.sections()
    except Unauthorized:
        LOG.error("Plex rejected the token. Verify PLEX_TOKEN.")
        return 3
    except Exception as exc:
        LOG.exception("Could not connect to Plex: %s", exc)
        return 4

    LOG.info("Connected to Plex server %s (%s)", plex.friendlyName, plex.version)

    movies: list[dict[str, Any]] = []
    shows: list[dict[str, Any]] = []
    episodes: list[dict[str, Any]] = []
    collections: list[dict[str, Any]] = []

    relevant_sections = [
        section for section in sections
        if section.type in {"movie", "show"}
        and (not requested or section.title.casefold() in requested)
    ]

    if not relevant_sections:
        LOG.error("No matching movie or show libraries found.")
        LOG.info("Available libraries: %s", ", ".join(s.title for s in sections))
        return 5

    for section in relevant_sections:
        LOG.info("Reading %s library: %s", section.type, section.title)
        collections.extend(collection_rows(section))
        items = section.all()
        total = len(items)

        for index, item in enumerate(items, start=1):
            try:
                item.reload()
                if section.type == "movie":
                    movies.append(movie_row(section.title, item))
                elif section.type == "show":
                    shows.append(show_row(section.title, item))
                    if args.include_episodes:
                        for episode in item.episodes():
                            try:
                                episode.reload()
                                episodes.append(episode_row(section.title, episode))
                            except Exception as exc:
                                LOG.warning(
                                    "Could not export episode %s / %s: %s",
                                    safe_attr(item, "title", "?"),
                                    safe_attr(episode, "title", "?"),
                                    exc,
                                )
            except Exception as exc:
                LOG.warning("Could not export %s: %s", safe_attr(item, "title", "?"), exc)

            if index % 100 == 0 or index == total:
                LOG.info("%s: %s/%s items", section.title, index, total)

    movies.sort(key=lambda r: (str(r.get("sort_title") or r.get("title")).casefold(), str(r.get("year"))))
    shows.sort(key=lambda r: str(r.get("sort_title") or r.get("title")).casefold())
    episodes.sort(key=lambda r: (
        str(r.get("show_title")).casefold(),
        int(r.get("season_number") or 0),
        int(r.get("episode_number") or 0),
    ))
    collections.sort(key=lambda r: (str(r.get("library")).casefold(), str(r.get("title")).casefold()))

    write_csv(output / "movies.csv", movies, MOVIE_FIELDS)
    write_csv(output / "shows.csv", shows, SHOW_FIELDS)
    if args.include_episodes:
        write_csv(output / "episodes.csv", episodes, EPISODE_FIELDS)
    write_csv(output / "collections.csv", collections, COLLECTION_FIELDS)

    summary = build_summary(plex.friendlyName, movies, shows, episodes, collections)
    (output / "library_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    (output / "library_report.html").write_text(build_html(summary), encoding="utf-8")

    LOG.info("Export complete: %s", output.resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
