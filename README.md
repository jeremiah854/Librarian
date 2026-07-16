# Plex Librarian

Plex Librarian turns a Plex collection into a persistent local catalog, enriches
that catalog with verified external metadata, finds titles that are not already
owned, and uses local embeddings plus a constrained local LLM to explain and
rerank recommendations.

Version `1.1.0-dev.1` is the first SQL- and Ollama-enabled release.

## What is implemented

- SQLite is the authoritative application datastore at `/config/librarian.db`.
- Alembic applies versioned schema migrations automatically.
- Existing Phase 1 CSV exports can be imported idempotently.
- Separate Plex editions with the same title and year remain distinct.
- TMDb IDs are matched and detailed metadata is cached locally.
- TMDb recommendation and similar-title endpoints generate verified candidates.
- Owned titles are removed by TMDb ID, IMDb ID, and normalized title/year.
- EmbeddingGemma vectors are stored in SQLite as compact float32 blobs.
- Llama 3.2 3B reranks a verified shortlist using JSON-schema-constrained output.
- Every “because you own” title is validated against the local Plex catalog.
- Recommendation runs, evidence, external ratings, and user feedback persist.
- CSV, JSON, and HTML remain available as report/export formats.
- The legacy Phase 2 report remains available during the transition.

## Provider status

| Provider | Status in this release |
|---|---|
| Plex | Read-only export and SQL import implemented |
| TMDb | Matching, enrichment, candidate generation, ratings, and cache implemented |
| Ollama | Embeddings and structured local-LLM reranking implemented |
| IMDb noncommercial datasets | Schema is ready; importer is planned for the next provider release |
| Rotten Tomatoes | No scraper is included; a supported/licensed adapter remains future work |

This product uses the TMDB API but is not endorsed or certified by TMDB.

## Data flow

```text
Plex API
  -> CSV compatibility export
  -> SQLite catalog
  -> TMDb ID matching and provider cache
  -> verified recommendation candidates
  -> EmbeddingGemma semantic evidence
  -> deterministic score
  -> local Llama structured reranking
  -> validated recommendations and feedback
  -> dashboard / JSON / CSV / HTML
```

## Persistent paths

```text
/config/librarian.db                  SQLite database
/config/backups/                      Online SQLite backups and metadata
/output/movies.csv                    compatibility export
/output/recommendations_dynamic.csv   latest dynamic recommendations
/output/recommendations_dynamic.json  machine-readable result
/output/recommendations_dynamic.html  recommendation report
```

The database and reports are deliberately separate. Deleting `/output` does not
delete the catalog, model feedback, provider cache, or recommendation history.

## Web security boundary

The web application does not provide user accounts or built-in authentication.
Deploy it only on a trusted private network or behind an authenticated reverse
proxy, and do not expose its port directly to the public Internet. Feedback
mutations reject browser requests whose `Origin` does not match the request host;
non-browser API clients that omit `Origin` remain supported. Configure the proxy
to preserve the original `Host` header so this same-origin check remains valid.

## ARR/Argus deployment

The repository is intended to live beside the existing ARR/Argus Compose file:

```text
/docker/compose/
├── docker-compose.yml
├── librarian/
│   ├── compose.arr-stack.yaml
│   ├── config/
│   └── output/
└── ollama/
    └── models/
```

The `tools/arr-compose` helper combines the existing stack and
`compose.arr-stack.yaml` without destructively editing the base Compose file.

Validate the combined configuration:

```bash
cd /docker/compose/librarian
./tools/arr-compose config
./tools/arr-compose config --services
```

Start or rebuild the two relevant services:

```bash
./tools/arr-compose up -d --build librarian ollama
```

Check them:

```bash
./tools/arr-compose ps librarian ollama
./tools/arr-compose logs --tail=100 librarian ollama
```

## Configuration

Copy `.env.example` to `.env` and preserve the existing Plex values. Add a TMDb
application access token and the local model settings:

```dotenv
DATABASE_URL=sqlite:////config/librarian.db
BACKUP_DIR=/config/backups

TMDB_ACCESS_TOKEN=replace_with_tmdb_bearer_token
TMDB_LANGUAGE=en-US
TMDB_REGION=US

LLM_ENABLED=true
LLM_BASE_URL=http://ollama:11434
LLM_MODEL=llama3.2:3b-instruct-q4_K_M
LLM_CONTEXT_LENGTH=4096
LLM_TEMPERATURE=0

EMBEDDINGS_ENABLED=true
EMBEDDING_BASE_URL=http://ollama:11434
EMBEDDING_MODEL=embeddinggemma
EMBEDDING_BATCH_SIZE=16
```

Do not commit `.env`; it contains Plex and TMDb credentials.

In ARR-overlay mode, the Librarian `.env` file is passed into the container,
but Compose interpolation variables such as `PUID`, `PGID`, `TZ`,
`LIBRARIAN_PORT`, and `OLLAMA_MODELS_DIR` come from the ARR stack's top-level
`.env` file or the invoking shell. Their defaults are suitable when the host
account is UID/GID 1000 and port 8787 is available. Confirm ownership with
`id -u` and `id -g` before deployment.

## Models

The validated P2000 configuration uses:

```text
Generation:  llama3.2:3b-instruct-q4_K_M
Embeddings:  embeddinggemma
Context:     4096 for Llama; EmbeddingGemma uses its model limit
Parallelism: one request and one loaded model
```

Pull models when they are not already installed:

```bash
./tools/arr-compose exec ollama ollama pull llama3.2:3b-instruct-q4_K_M
./tools/arr-compose exec ollama ollama pull embeddinggemma
```

Confirm GPU placement:

```bash
./tools/arr-compose exec ollama ollama ps
nvidia-smi
```

## Upgrade from `1.0.0-dev.2`

Back up the database safely before changing code:

```text
librarian db integrity-check
librarian db backup
```

Backups use SQLite's online backup API, are stored under `BACKUP_DIR`, and have
JSON metadata containing the UTC creation time and Alembic schema revision.
Pending Alembic upgrades automatically create and validate a backup first. If
that backup fails, the migration is not run. Operators are responsible for
backup retention and available storage.

Fetch the new release bundle into the existing Git repository:

```bash
git status
git fetch /path/to/plex-librarian-v1.1-dev1.bundle main
git merge --ff-only FETCH_HEAD
```

If `git status` is not clean, commit or preserve local changes before merging.
The ignored `.env`, `config/`, and `output/` contents are not replaced by Git.

Rebuild and apply migrations:

```bash
./tools/arr-compose up -d --build librarian ollama
./tools/arr-compose exec librarian librarian db upgrade
./tools/arr-compose exec librarian librarian doctor
```

## First SQL import

Import the existing Phase 1 files already present under `/output`:

```bash
./tools/arr-compose exec librarian librarian import-sql
```

The importer is idempotent. Repeating the command records another sync run but
does not duplicate unchanged library items, credits, genres, or media variants.

A full Plex refresh now performs three operations:

```text
Plex export -> SQLite import -> legacy Phase 2 report
```

Run it with:

```bash
./tools/arr-compose exec librarian librarian refresh
```

## Intelligence pipeline

Run each stage separately when diagnosing or tuning:

```bash
./tools/arr-compose exec librarian librarian enrich
./tools/arr-compose exec librarian librarian candidates
./tools/arr-compose exec librarian librarian embed
./tools/arr-compose exec librarian librarian recommend
```

Or run the complete sequence:

```bash
./tools/arr-compose exec librarian librarian intelligence
```

The first embedding pass processes all movies plus current candidates. Later
passes skip rows whose semantic input hash has not changed.

## CLI

```text
librarian serve
librarian doctor
librarian db upgrade
librarian db status
librarian db integrity-check
librarian db backup
librarian export
librarian import-sql [--input PATH]
librarian analyze
librarian refresh
librarian enrich [--limit N] [--force]
librarian candidates [--seeds N] [--limit N] [--pages N]
librarian embed [--limit N] [--library-only | --candidates-only]
librarian recommend [--limit N]
librarian intelligence
```

## API

```text
GET  /health
GET  /api/status
GET  /api/recommendations
POST /api/feedback
DELETE /api/feedback/{candidate_id}
POST /api/jobs/export
POST /api/jobs/import
POST /api/jobs/refresh
POST /api/jobs/enrich
POST /api/jobs/candidates
POST /api/jobs/embed
POST /api/jobs/recommend
POST /api/jobs/intelligence
GET  /report
GET  /recommendations-report
GET  /recommendations
```

Feedback actions currently stored by the API include:

```text
wanted, loved, liked, disliked, not_interested, hide, already_own,
more_like_this, less_like_this, wrong_match
```

Negative feedback is already used to suppress candidates. More detailed
preference learning will be layered on top of this history.

The recommendation review dashboard reads the latest completed recommendation
run directly from SQLite. It displays persisted scores, explanations, verified
owned-title evidence, candidate-source provenance, and the current feedback
state without contacting Plex, TMDb, Ollama, or another provider. Feedback is
idempotent: one action is active per candidate, selecting another action
replaces it, and `DELETE /api/feedback/{candidate_id}` removes the current state
while retaining inactive history.

## Recommendation guardrails

The LLM is not asked to invent movies. Before it runs, Librarian has already:

1. resolved a real TMDb candidate;
2. excluded owned titles;
3. computed deterministic source, rating, popularity, and semantic scores;
4. selected verified owned-film evidence;
5. constrained the response to a JSON schema containing only permitted IDs.

Returned candidate and evidence IDs are validated again before persistence. A
failed LLM response falls back to the deterministic score rather than aborting
the recommendation run.

## Development

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
ruff check .
pytest
```

The test suite covers migrations, duplicate editions, idempotent high-volume
imports, TMDb and Ollama clients, vector persistence, structured reranking, and
recommendation evidence.
