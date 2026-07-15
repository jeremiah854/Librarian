# Architecture

Librarian 1.0 is being separated into four boundaries:

1. **Plex export** — read-only extraction of library and media metadata.
2. **Collection analysis** — profile, franchise gaps, unwatched titles, and upgrade candidates.
3. **Recommendation services** — candidate generation, ownership matching, evidence, and scoring.
4. **Presentation** — CLI, API, dashboard, CSV/JSON, and HTML report outputs.

The validated Phase 2 exporter and analyzer remain in `exporter_legacy.py` and
`analyzer_legacy.py`. This preserves a working system while those boundaries are
replaced incrementally with native services and tests.

## Planned next modules

- `catalog.py`: normalized local title and external-ID index.
- `tmdb.py`: rate-limited metadata enrichment with SQLite caching.
- `matching.py`: TMDb/IMDb-first ownership matching.
- `recommendations.py`: explainable scoring and “because you own…” evidence.
- `health.py`: metadata, quality, duplicate-edition, and franchise checks.
- `scheduler.py`: periodic refreshes.
