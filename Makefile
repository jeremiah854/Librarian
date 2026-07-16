.PHONY: help test lint standalone-up standalone-down arr-config arr-build arr-up arr-logs db import-sql analyze refresh enrich candidates embed recommend intelligence

help:
	@printf '%s\n' \
	  'make test            Run tests' \
	  'make lint            Run Ruff' \
	  'make standalone-up   Start Librarian and Ollama' \
	  'make arr-config      Validate combined ARR/Argus overlay' \
	  'make arr-up          Build and start Librarian and Ollama' \
	  'make db              Apply database migrations' \
	  'make import-sql      Import the existing Plex CSV export' \
	  'make refresh         Export Plex, import SQL, and run legacy analysis' \
	  'make intelligence    Run the complete external/embedding/LLM pipeline'

test:
	pytest

lint:
	ruff check .

standalone-up:
	docker compose up -d --build librarian ollama

standalone-down:
	docker compose down

arr-config:
	./tools/arr-compose config

arr-build:
	./tools/arr-compose build librarian

arr-up:
	./tools/arr-compose up -d --build librarian ollama

arr-logs:
	./tools/arr-compose logs -f librarian ollama

db:
	./tools/arr-compose exec librarian librarian db upgrade

import-sql:
	./tools/arr-compose exec librarian librarian import-sql

analyze:
	./tools/arr-compose exec librarian librarian analyze

refresh:
	./tools/arr-compose exec librarian librarian refresh

enrich:
	./tools/arr-compose exec librarian librarian enrich

candidates:
	./tools/arr-compose exec librarian librarian candidates

embed:
	./tools/arr-compose exec librarian librarian embed

recommend:
	./tools/arr-compose exec librarian librarian recommend

intelligence:
	./tools/arr-compose exec librarian librarian intelligence
