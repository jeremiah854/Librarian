# Plex Librarian

Plex Librarian exports Plex metadata, analyzes the shape of a collection,
identifies collection gaps, and serves the generated report through a small web
application.

This `1.0.0-dev.2` repository keeps the validated Phase 2 exporter and analyzer
working while introducing a maintainable package, CLI, API, dashboard, tests,
and Docker deployment.

## Recommended location

Place the repository beside the existing ARR/Argus Compose file:

```text
/docker/compose/
├── docker-compose.yml        # existing ARR/Argus stack; compose.yml also works
└── librarian/
    ├── compose.arr-stack.yaml
    ├── Dockerfile
    ├── src/
    ├── config/
    └── output/
```

## Install from the Git bundle

The release includes a Git bundle. On Onyxia:

```bash
cd /docker/compose
mv librarian librarian-v0.2-backup
git clone /path/to/plex-librarian-v1.0-dev2.bundle librarian
cd librarian
cp .env.example .env
```

Copy the Plex values from the previous `.env`, then confirm ownership values:

```bash
id -u
id -g
nano .env
```

The repository's `.env` contains Plex credentials and is intentionally ignored
by Git. In standalone mode, Compose also reads `PUID`, `PGID`, and
`LIBRARIAN_PORT` from this file. In ARR-stack overlay mode, those interpolation
values come from the ARR stack's top-level `.env` or the invoking shell; their
defaults are `1000`, `1000`, and `8787`.

## Preserve the existing Phase 2 export

```bash
cd /docker/compose/librarian
./tools/migrate-v02-output
```

A different source can be supplied explicitly:

```bash
./tools/migrate-v02-output /path/to/old/output
```

## Add Librarian to the ARR/Argus stack

No destructive edit of the existing Compose file is required. The helper
combines the base file with `compose.arr-stack.yaml` as one Compose project.
Librarian therefore uses the same default project network as Argus and the ARR
services.

Validate the combined configuration:

```bash
cd /docker/compose/librarian
./tools/arr-compose config
```

The helper searches the repository's parent directory for `compose.yml`,
`compose.yaml`, `docker-compose.yml`, or `docker-compose.yaml`. When the ARR
stack lives elsewhere, point to it explicitly:

```bash
ARR_COMPOSE_FILE=/docker/compose/arr-stack/docker-compose.yml \
  ./tools/arr-compose config
```

Build and start only Librarian:

```bash
./tools/arr-compose up -d --build librarian
./tools/arr-compose ps librarian
./tools/arr-compose logs -f librarian
```

Dashboard:

```text
http://ONYXIA-IP:8787
```

Health check:

```bash
curl -fsS http://127.0.0.1:8787/health
```

## Run the analysis

Analyze an existing `output/movies.csv`:

```bash
./tools/arr-compose exec librarian librarian analyze
```

Export fresh metadata from Plex and analyze it:

```bash
./tools/arr-compose exec librarian librarian refresh
```

Other CLI commands:

```bash
./tools/arr-compose exec librarian librarian doctor
./tools/arr-compose exec librarian librarian export
./tools/arr-compose exec librarian librarian --version
```

## API

```text
GET  /health
GET  /api/status
POST /api/jobs/export
POST /api/jobs/analyze
POST /api/jobs/refresh
GET  /report
```

## Standalone deployment

From the repository directory:

```bash
cp .env.example .env
nano .env
docker compose up -d --build
```

## Publish to a remote Git host

The release is already initialized with Git history. After creating an empty
repository on GitHub, GitLab, Gitea, or another host:

```bash
cd /docker/compose/librarian
git remote add origin <REMOTE-REPOSITORY-URL>
git push -u origin main
```

Do not force-add `.env`; it contains the Plex token.

## Next development phase

The next implementation replaces title-only candidate matching with a local
catalog indexed primarily by TMDb and IMDb identifiers, then adds cached TMDb
enrichment and explainable “because you own…” recommendation evidence.
