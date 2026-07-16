# Validation — 1.1.0-dev.1

Validation performed on July 16, 2026.

## Automated checks

```text
Ruff:  clean
Pytest: 12 passed
Python compileall: clean
```

Coverage includes:

- Alembic migration to revision `0002`;
- idempotent CSV import;
- preservation of separate Plex editions;
- TMDb endpoint and ownership-exclusion behavior;
- exclusion of alternate TMDb records that resolve to an owned IMDb title;
- replacement of stale candidate-source evidence between provider runs;
- external rating provenance;
- Ollama embeddings and structured JSON parsing;
- float32 vector persistence;
- deterministic plus LLM recommendation persistence;
- verified “because you own” evidence.

## Full supplied-library import

The importer was run against the supplied exports:

```text
Movies:             2,625
Shows:                496
Library items:      3,121
Credits:          192,263
Genre links:       12,183
Collection links:       1
SQLite revision:     0002
Database size:      ~33 MB before provider/embedding data
Observed import:     9.05 seconds in the validation container
Repeat import:       1.55 seconds; 3,121 rows unchanged
```

A repeat import is covered by automated tests and leaves unchanged items intact.

## Distribution test

A wheel was built, inspected, installed into a clean virtual environment, and
used to create a new SQLite database. Both packaged Alembic revisions were
present and the clean install reached revision `0002`.

## Compose validation

Both YAML files were parsed and contain `librarian` and `ollama` services with a
single NVIDIA GPU reservation. The validation container does not include the
Docker executable, so `docker compose config` and image build were not executed
there. They must be run on Onyxia before deployment.

## External-service boundary

Live TMDb calls were not made because no user access token was supplied to the
validation environment. TMDb behavior is covered with an HTTP mock transport.
Ollama behavior is also covered with mocks; the user separately confirmed the
real P2000 reports the generation and embedding models at 100% GPU residency.
