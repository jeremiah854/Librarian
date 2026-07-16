# Changelog

## 1.1.0-dev.1 — 2026-07-16

- Made SQLite the authoritative datastore under `/config`.
- Added SQLAlchemy models and two Alembic migrations.
- Added a batched, idempotent CSV importer validated against 3,121 Plex items,
  192,263 credits, and 12,183 genre links.
- Preserved distinct Plex editions with the same title and year.
- Added TMDb ID matching, metadata caching, external rating provenance, and
  dynamic recommendation/similar candidate aggregation.
- Added layered ownership checks using TMDb ID, IMDb ID, and normalized
  title/year, including alternate-provider-record detection.
- Kept historical candidate metadata while limiting recommendation eligibility
  to source evidence from the latest candidate-generation pass.
- Added persistent EmbeddingGemma vectors and incremental content hashing.
- Added deterministic scoring plus JSON-schema-constrained local Llama reranking.
- Added validated “because you own” evidence and deterministic fallback.
- Added recommendation history, feedback storage, dynamic JSON/CSV/HTML reports,
  dashboard jobs, and recommendation APIs.
- Added Ollama GPU service definitions for standalone and ARR overlay deployment.
- Expanded the 12-test suite to cover database, imports, providers, embeddings,
  candidate refresh behavior, and LLM output.

## 1.0.0-dev.2 — 2026-07-15

- Created a package-based application and CLI.
- Added a persistent FastAPI dashboard and job API.
- Added a safe ARR/Argus Compose overlay and helper command.
- Preserved the validated Phase 2 exporter and analyzer.
- Added Docker health checks, non-root execution, tests, and CI.
- Added Git-ready documentation and migration tooling.
