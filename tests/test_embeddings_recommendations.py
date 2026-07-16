from __future__ import annotations

import json

from sqlalchemy import func, select

from librarian.db import session_scope, upgrade_database
from librarian.embeddings import generate_embeddings, pack_vector, unpack_vector
from librarian.models import (
    Candidate,
    CandidateSource,
    Genre,
    LibraryItem,
    Recommendation,
    RecommendationSource,
)
from librarian.recommendations import latest_recommendations, run_recommendations


class FakeEmbeddingClient:
    def embed(self, model: str, inputs: list[str]) -> list[list[float]]:
        assert model == "embedding-test"
        vectors = []
        for value in inputs:
            if "Candidate Film" in value:
                vectors.append([0.95, 0.05, 0.0])
            elif "Owned One" in value:
                vectors.append([1.0, 0.0, 0.0])
            else:
                vectors.append([0.0, 1.0, 0.0])
        return vectors


class FakeLLMClient:
    def chat_structured(self, **kwargs):
        schema = kwargs["schema"]
        candidate_id = schema["properties"]["candidate_id"]["enum"][0]
        evidence_ids = schema["properties"]["because_you_own_ids"]["items"]["enum"]
        return {
            "candidate_id": candidate_id,
            "compatibility_score": 94,
            "confidence": "high",
            "because_you_own_ids": evidence_ids[:2],
            "strengths": ["Strong thematic fit", "Matches collection era"],
            "concerns": ["Slightly darker tone"],
            "explanation": "A verified fit based on the supplied collection evidence.",
        }


def test_embeddings_and_llm_recommendations_are_persisted(configured_settings) -> None:
    upgrade_database(configured_settings)
    with session_scope(configured_settings) as session:
        science_fiction = Genre(name="Science Fiction")
        action = Genre(name="Action")
        owned_one = LibraryItem(
            media_type="movie",
            library_name="Movies",
            plex_rating_key="1",
            title="Owned One",
            normalized_title="owned one",
            year=1987,
            summary="Alien action with practical effects.",
            genres=[science_fiction, action],
        )
        owned_two = LibraryItem(
            media_type="movie",
            library_name="Movies",
            plex_rating_key="2",
            title="Owned Two",
            normalized_title="owned two",
            year=1991,
            summary="A family fantasy adventure.",
            genres=[action],
        )
        candidate = Candidate(
            tmdb_id=99,
            title="Candidate Film",
            normalized_title="candidate film",
            year=1988,
            overview="Alien police action with practical creature effects.",
            genres_json=json.dumps(["Science Fiction", "Action"]),
            keywords_json=json.dumps(["alien", "police", "practical effects"]),
            directors_json="[]",
            actors_json="[]",
            vote_average=7.4,
            vote_count=4500,
            popularity=15.0,
        )
        session.add_all([owned_one, owned_two, candidate])
        session.flush()
        session.add(
            CandidateSource(
                candidate_id=candidate.id,
                seed_library_item_id=owned_one.id,
                source_type="tmdb_recommendation",
                source_rank=1,
                source_score=1.0,
            )
        )

    embedding_stats = generate_embeddings(configured_settings, client=FakeEmbeddingClient())
    assert embedding_stats.generated == 3
    rerun = generate_embeddings(configured_settings, client=FakeEmbeddingClient())
    assert rerun.unchanged == 3

    result = run_recommendations(configured_settings, result_count=1, llm_client=FakeLLMClient())
    assert result.recommendations_saved == 1
    assert result.llm_failures == 0
    assert (configured_settings.output_dir / "recommendations_dynamic.html").exists()

    latest = latest_recommendations(configured_settings, limit=1)
    assert latest[0]["title"] == "Candidate Film"
    assert latest[0]["score"] > 80
    assert latest[0]["because_you_own"][0]["title"] == "Owned One"
    with session_scope(configured_settings) as session:
        assert session.scalar(select(func.count()).select_from(Recommendation)) == 1
        source = session.scalar(select(RecommendationSource))
        assert source is not None
        assert source.seed_library_item_id == owned_one.id
        assert source.source_type == "tmdb_recommendation"


def test_vector_round_trip() -> None:
    payload, dimensions, norm = pack_vector([1.0, 2.0, 3.0])
    restored = unpack_vector(payload, dimensions)
    assert dimensions == 3
    assert norm > 3.7
    assert restored.tolist() == [1.0, 2.0, 3.0]
