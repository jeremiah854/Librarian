from __future__ import annotations

import time
from collections.abc import Iterator
from typing import Any

import httpx

from librarian import __version__


class TMDbError(RuntimeError):
    pass


class TMDbClient:
    def __init__(
        self,
        access_token: str,
        *,
        language: str = "en-US",
        region: str = "US",
        timeout: int = 30,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if not access_token:
            raise ValueError("TMDb access token is required")
        self.language = language
        self.region = region
        self._client = httpx.Client(
            base_url="https://api.themoviedb.org/3",
            timeout=timeout,
            transport=transport,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/json",
                "User-Agent": f"Plex-Librarian/{__version__}",
            },
        )

    def __enter__(self) -> TMDbClient:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        self._client.close()

    def _request(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        merged = {"language": self.language}
        if params:
            merged.update({key: value for key, value in params.items() if value is not None})
        last_error: Exception | None = None
        for attempt in range(4):
            try:
                response = self._client.get(path, params=merged)
                if response.status_code == 429:
                    delay = float(response.headers.get("Retry-After", "1"))
                    time.sleep(min(delay, 10))
                    continue
                response.raise_for_status()
                payload = response.json()
                if not isinstance(payload, dict):
                    raise TMDbError(f"Unexpected TMDb response for {path}")
                return payload
            except (httpx.HTTPError, ValueError, TMDbError) as exc:
                last_error = exc
                if attempt == 3:
                    break
                time.sleep(0.5 * (2**attempt))
        raise TMDbError(f"TMDb request failed for {path}: {last_error}")

    def configuration(self) -> dict[str, Any]:
        return self._request("/configuration")

    def find_by_imdb(self, imdb_id: str) -> list[dict[str, Any]]:
        payload = self._request(
            f"/find/{imdb_id}", {"external_source": "imdb_id"}
        )
        results = payload.get("movie_results", [])
        return results if isinstance(results, list) else []

    def search_movie(self, query: str, year: int | None = None) -> list[dict[str, Any]]:
        payload = self._request(
            "/search/movie",
            {
                "query": query,
                "year": year,
                "include_adult": "false",
                "region": self.region,
            },
        )
        results = payload.get("results", [])
        return results if isinstance(results, list) else []

    def movie_details(self, movie_id: int) -> dict[str, Any]:
        return self._request(
            f"/movie/{movie_id}",
            {"append_to_response": "credits,keywords,external_ids"},
        )

    def recommendations(self, movie_id: int, page: int = 1) -> list[dict[str, Any]]:
        payload = self._request(
            f"/movie/{movie_id}/recommendations", {"page": page}
        )
        results = payload.get("results", [])
        return results if isinstance(results, list) else []

    def similar(self, movie_id: int, page: int = 1) -> list[dict[str, Any]]:
        payload = self._request(f"/movie/{movie_id}/similar", {"page": page})
        results = payload.get("results", [])
        return results if isinstance(results, list) else []

    def recommendation_sources(
        self, movie_id: int, pages: int = 1
    ) -> Iterator[tuple[str, int, dict[str, Any]]]:
        for source_name, loader in (
            ("tmdb_recommendation", self.recommendations),
            ("tmdb_similar", self.similar),
        ):
            rank = 0
            for page in range(1, pages + 1):
                for result in loader(movie_id, page):
                    rank += 1
                    yield source_name, rank, result
