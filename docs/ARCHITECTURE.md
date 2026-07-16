# Architecture

## Boundaries

Librarian 1.1 is divided into six boundaries:

1. **Plex extraction** — read-only collection and media metadata.
2. **Catalog persistence** — SQLite, SQLAlchemy, and Alembic.
3. **External providers** — TMDb today; IMDb and licensed rating providers later.
4. **Retrieval and scoring** — provider candidates, ownership exclusion, embeddings,
   and deterministic scoring.
5. **Model reasoning** — constrained Ollama reranking and explanations.
6. **Presentation and feedback** — CLI, API, dashboard, reports, and user signals.

The validated exporter and legacy analyzer remain in `exporter_legacy.py` and
`analyzer_legacy.py`. They provide compatibility while SQL-native reporting is
expanded.

## SQLite

`/config/librarian.db` is authoritative. Important tables include:

```text
library_items
credits
genres
library_item_genres
media_variants
collections
provider_records
external_ratings
candidates
candidate_sources
embeddings
recommendation_runs
recommendations
recommendation_evidence
user_feedback
sync_runs
```

SQLite is configured with foreign keys, WAL mode, normal synchronous behavior,
and a busy timeout. Alembic owns schema evolution.

## Identity and ownership

Ownership checks are ordered by confidence:

```text
TMDb ID
IMDb ID
Plex rating key within media type
normalized title + year
```

The title/year fallback exists for incomplete metadata, but distinct Plex rating
keys preserve alternate editions.

## Provider cache

Raw provider payloads are retained with:

```text
provider
entity type
external ID
payload hash
fetched and expiration timestamps
related library item or candidate
```

Structured scores are also copied into `external_ratings` with provider,
rating type, scale, normalized value, and vote count. This permits IMDb, TMDb,
critic, and audience sources to coexist without conflating their meaning.

## Candidate generation

Representative owned titles with verified TMDb IDs are selected as seeds.
Librarian aggregates TMDb recommendation and similar-title results, gives the
recommendation endpoint a higher source weight, excludes owned titles, fetches
details for the strongest candidates, and records every seed/source relationship.

## Embeddings

Semantic text contains verified title metadata, genres, keywords, directors,
principal cast, and summary. EmbeddingGemma returns normalized vectors. Librarian
stores float32 bytes, dimensions, norm, content hash, provider, and model.

The content hash makes embedding generation incremental. A vector is regenerated
only when its source text or model changes.

## Deterministic recommendation score

The current base score combines:

```text
40% provider-source overlap
35% semantic similarity to owned films
20% external quality adjusted for vote confidence
 5% provider popularity
```

Weights are explicit and can later move to configuration or a learned reranker.

## Local LLM

Llama receives only:

- one verified candidate;
- its known metadata and deterministic score;
- a small set of verified owned-film evidence;
- a JSON schema that restricts candidate and evidence IDs.

It returns a compatibility score, confidence, selected evidence IDs, strengths,
concerns, and an explanation. Librarian validates all IDs and score ranges. Model
failure causes deterministic fallback.

## Future provider work

### IMDb datasets

The next provider release should import the official noncommercial TSV datasets
into local staging tables, then populate canonical IMDb ratings and vote counts
without per-title web requests.

### Rotten Tomatoes

No scraper should be added. Integration should use a documented and permitted
licensed source, represented through the existing provider and external-rating
interfaces.

### Feedback learning

The `user_feedback` table is available now. Future scoring should give explicit
signals greater weight than passive ownership and incomplete Plex watch counts.
