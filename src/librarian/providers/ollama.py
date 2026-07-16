from __future__ import annotations

import time
from typing import Any

import httpx

from librarian import __version__


class OllamaError(RuntimeError):
    pass


class OllamaClient:
    def __init__(
        self,
        base_url: str,
        *,
        timeout: int = 300,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._client = httpx.Client(
            base_url=base_url.rstrip("/"),
            timeout=timeout,
            transport=transport,
            headers={"User-Agent": f"Plex-Librarian/{__version__}"},
        )

    def __enter__(self) -> OllamaClient:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        self._client.close()

    def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        last_error: Exception | None = None
        for attempt in range(3):
            try:
                response = self._client.post(path, json=payload)
                response.raise_for_status()
                data = response.json()
                if not isinstance(data, dict):
                    raise OllamaError(f"Unexpected Ollama response from {path}")
                return data
            except (httpx.HTTPError, ValueError, OllamaError) as exc:
                last_error = exc
                if attempt == 2:
                    break
                time.sleep(0.5 * (2**attempt))
        raise OllamaError(f"Ollama request failed for {path}: {last_error}")

    def tags(self) -> dict[str, Any]:
        response = self._client.get("/api/tags")
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict):
            raise OllamaError("Unexpected Ollama tags response")
        return payload

    def embed(self, model: str, inputs: list[str]) -> list[list[float]]:
        payload = self._post(
            "/api/embed",
            {"model": model, "input": inputs, "truncate": True, "keep_alive": "5m"},
        )
        vectors = payload.get("embeddings")
        if not isinstance(vectors, list) or len(vectors) != len(inputs):
            raise OllamaError(
                f"Expected {len(inputs)} embeddings, received {len(vectors or [])}"
            )
        return [[float(value) for value in vector] for vector in vectors]

    def chat_structured(
        self,
        *,
        model: str,
        messages: list[dict[str, str]],
        schema: dict[str, Any],
        context_length: int,
        temperature: float,
    ) -> dict[str, Any]:
        payload = self._post(
            "/api/chat",
            {
                "model": model,
                "messages": messages,
                "stream": False,
                "format": schema,
                "keep_alive": "5m",
                "options": {
                    "temperature": temperature,
                    "num_ctx": context_length,
                },
            },
        )
        message = payload.get("message") or {}
        content = message.get("content")
        if not isinstance(content, str):
            raise OllamaError("Ollama structured response did not contain message.content")
        try:
            import json

            parsed = json.loads(content)
        except (TypeError, ValueError) as exc:
            raise OllamaError(f"Ollama returned invalid JSON: {content[:300]}") from exc
        if not isinstance(parsed, dict):
            raise OllamaError("Ollama structured response must be an object")
        parsed["_runtime"] = {
            "load_duration_ns": payload.get("load_duration", 0),
            "prompt_eval_count": payload.get("prompt_eval_count", 0),
            "prompt_eval_duration_ns": payload.get("prompt_eval_duration", 0),
            "eval_count": payload.get("eval_count", 0),
            "eval_duration_ns": payload.get("eval_duration", 0),
        }
        return parsed
