# Plex Librarian Development Instructions

## Project

Plex Librarian is a Python 3.12 application using:

- FastAPI
- SQLAlchemy
- Alembic
- SQLite
- PlexAPI
- TMDb
- Ollama
- EmbeddingGemma
- Llama 3.2

The development repository must not use the production database or production
environment file.

## Repository safety

- Work only inside this repository.
- Never edit `/docker/compose/librarian`.
- Never read, print, copy, or modify a production `.env` file.
- Never read or modify `/docker/compose/librarian/config/librarian.db`.
- Never commit `.env`, SQLite databases, provider tokens, generated reports,
  model files, or runtime configuration.
- Use temporary SQLite databases for tests.
- Do not use `sudo`.
- Do not modify `/etc/fstab`, systemd, Docker daemon configuration, host
  packages, storage devices, or NVIDIA drivers.
- Never run `docker system prune`, `docker volume prune`, `mkfs`, `fsck`,
  `wipefs`, `fdisk`, or destructive database commands.
- Do not start or stop production containers without explicit approval.

## Development workflow

- Start each feature from an updated `main` branch.
- Use a focused feature branch.
- For complex work, present a plan before editing.
- Keep changes limited to the requested task.
- Preserve deterministic recommendation behavior when Ollama is unavailable.
- Treat provider data and SQLite as authoritative.
- Treat LLM output as untrusted until all returned IDs are validated.
- Do not scrape Rotten Tomatoes.
- Retain provider provenance for ratings and metadata.
- Do not move or replace an existing release tag.
- Create Comments for each unique function so a human reviewer could understand in english what it is doing.
- Ensure all variables, regardless of length, are descriptive and easy to understand what they are storing.

## Required validation

Before declaring a coding task complete, run the applicable commands:

```bash
ruff check .
pytest
python -m compileall -q src
