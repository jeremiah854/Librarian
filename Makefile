.PHONY: help test lint standalone-up standalone-down arr-config arr-build arr-up arr-logs analyze refresh

help:
	@printf '%s\n' \
	  'make test            Run tests' \
	  'make lint            Run Ruff' \
	  'make standalone-up   Start standalone Compose service' \
	  'make arr-config      Validate combined ARR/Argus + Librarian Compose' \
	  'make arr-up          Build and start Librarian in the ARR stack' \
	  'make analyze         Analyze the existing export' \
	  'make refresh         Export Plex and analyze'

test:
	pytest

lint:
	ruff check .

standalone-up:
	docker compose up -d --build

standalone-down:
	docker compose down

arr-config:
	./tools/arr-compose config

arr-build:
	./tools/arr-compose build librarian

arr-up:
	./tools/arr-compose up -d --build librarian

arr-logs:
	./tools/arr-compose logs -f librarian

analyze:
	./tools/arr-compose exec librarian librarian analyze

refresh:
	./tools/arr-compose exec librarian librarian refresh
