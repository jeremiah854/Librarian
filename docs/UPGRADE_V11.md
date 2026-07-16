# Upgrade to 1.1-dev1

## Preserve persistent state

```bash
cd /docker/compose/librarian
cp -a config "config.backup-$(date +%Y%m%d-%H%M%S)"
cp -a output "output.backup-$(date +%Y%m%d-%H%M%S)"
```

## Update the Git repository

```bash
git status
git fetch /path/to/plex-librarian-v1.1-dev1.bundle main
git merge --ff-only FETCH_HEAD
```

## Add configuration

Copy the new variables from `.env.example` into the existing ignored `.env`.
The required addition for the intelligence pipeline is `TMDB_ACCESS_TOKEN`.
The validated local model values are already documented in the example.

When using `tools/arr-compose`, application settings and credentials belong in
`librarian/.env`. Compose interpolation values (`PUID`, `PGID`, `TZ`,
`LIBRARIAN_PORT`, and `OLLAMA_MODELS_DIR`) belong in the ARR stack's top-level
`.env` file or must be exported in the shell. Verify the IDs with:

```bash
id -u
id -g
```

## Rebuild

```bash
./tools/arr-compose config
./tools/arr-compose up -d --build librarian ollama
```

## Initialize SQL

```bash
./tools/arr-compose exec librarian librarian db upgrade
./tools/arr-compose exec librarian librarian import-sql
./tools/arr-compose exec librarian librarian db status
```

The expected initial catalog count from the supplied export is 3,121 library
items: 2,625 movies and 496 shows.

## Generate recommendations

```bash
./tools/arr-compose exec librarian librarian intelligence
```

Or run stages separately for easier inspection:

```bash
./tools/arr-compose exec librarian librarian enrich
./tools/arr-compose exec librarian librarian candidates
./tools/arr-compose exec librarian librarian embed
./tools/arr-compose exec librarian librarian recommend
```
