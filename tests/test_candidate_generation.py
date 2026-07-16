from __future__ import annotations

from sqlalchemy import func, select

from librarian.db import session_scope, upgrade_database
from librarian.enrichment import generate_tmdb_candidates
from librarian.models import Candidate, CandidateSource, ExternalRating, LibraryItem


class FakeTMDbClient:
    def recommendation_sources(self, movie_id: int, pages: int = 1):
        assert movie_id == 1
        yield (
            "tmdb_recommendation",
            1,
            {
                "id": 2,
                "title": "New Candidate",
                "release_date": "1988-01-01",
            },
        )
        yield (
            "tmdb_similar",
            1,
            {
                "id": 2,
                "title": "New Candidate",
                "release_date": "1988-01-01",
            },
        )
        yield (
            "tmdb_recommendation",
            2,
            {
                "id": 1,
                "title": "Owned Seed",
                "release_date": "1987-01-01",
            },
        )

    def movie_details(self, movie_id: int):
        assert movie_id == 2
        return {
            "id": 2,
            "title": "New Candidate",
            "release_date": "1988-01-01",
            "overview": "A verified candidate.",
            "genres": [{"name": "Science Fiction"}],
            "keywords": {"keywords": [{"name": "alien"}]},
            "credits": {
                "crew": [{"job": "Director", "name": "Director"}],
                "cast": [{"name": "Actor"}],
            },
            "external_ids": {"imdb_id": "tt0000002"},
            "vote_average": 7.5,
            "vote_count": 1000,
            "popularity": 12.0,
            "original_language": "en",
        }


def test_candidate_generation_excludes_owned_and_stores_rating(configured_settings) -> None:
    upgrade_database(configured_settings)
    with session_scope(configured_settings) as session:
        session.add(
            LibraryItem(
                media_type="movie",
                library_name="Movies",
                plex_rating_key="seed",
                title="Owned Seed",
                normalized_title="owned seed",
                year=1987,
                tmdb_id=1,
                critic_rating=8.0,
            )
        )

    stats = generate_tmdb_candidates(
        configured_settings,
        seed_count=1,
        candidate_count=10,
        client=FakeTMDbClient(),
    )
    assert stats.candidates_saved == 1
    assert stats.excluded_owned == 1
    assert stats.sources_saved == 2

    with session_scope(configured_settings) as session:
        candidate = session.scalar(select(Candidate))
        assert candidate is not None
        assert candidate.title == "New Candidate"
        assert session.scalar(select(func.count()).select_from(CandidateSource)) == 2
        rating = session.scalar(select(ExternalRating))
        assert rating is not None
        assert rating.provider == "tmdb"
        assert rating.normalized_score == 0.75
