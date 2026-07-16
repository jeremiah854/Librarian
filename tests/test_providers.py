from __future__ import annotations

import json

import httpx

from librarian.providers.ollama import OllamaClient
from librarian.providers.tmdb import TMDbClient


def test_tmdb_client_uses_external_id_and_recommendation_endpoints() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer token"
        if request.url.path == "/3/find/tt123":
            return httpx.Response(200, json={"movie_results": [{"id": 12}]})
        if request.url.path == "/3/movie/12/recommendations":
            return httpx.Response(200, json={"results": [{"id": 99, "title": "Candidate"}]})
        if request.url.path == "/3/movie/12/similar":
            return httpx.Response(200, json={"results": [{"id": 100, "title": "Similar"}]})
        raise AssertionError(request.url)

    with TMDbClient("token", transport=httpx.MockTransport(handler)) as client:
        assert client.find_by_imdb("tt123")[0]["id"] == 12
        sources = list(client.recommendation_sources(12))
    assert [source[0] for source in sources] == ["tmdb_recommendation", "tmdb_similar"]


def test_ollama_client_parses_embeddings_and_structured_json() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        if request.url.path == "/api/embed":
            assert payload["model"] == "embedding-test"
            return httpx.Response(200, json={"embeddings": [[1.0, 0.0], [0.0, 1.0]]})
        if request.url.path == "/api/chat":
            return httpx.Response(
                200,
                json={
                    "message": {
                        "content": json.dumps({"candidate_id": 7, "compatibility_score": 91})
                    },
                    "eval_count": 10,
                },
            )
        raise AssertionError(request.url)

    with OllamaClient("http://ollama:11434", transport=httpx.MockTransport(handler)) as client:
        assert client.embed("embedding-test", ["one", "two"]) == [
            [1.0, 0.0],
            [0.0, 1.0],
        ]
        result = client.chat_structured(
            model="llama-test",
            messages=[{"role": "user", "content": "test"}],
            schema={"type": "object"},
            context_length=4096,
            temperature=0,
        )
    assert result["candidate_id"] == 7
    assert result["_runtime"]["eval_count"] == 10
