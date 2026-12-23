"""Calls to the models behind the gateway (any OpenAI-compatible server, e.g. Ollama)."""

from __future__ import annotations

from typing import Any, Protocol

import httpx

from .config import ModelConfig


class UpstreamError(Exception):
    """The model server failed, timed out or returned something unusable."""


class Upstream(Protocol):
    async def chat(self, model: ModelConfig, body: dict[str, Any]) -> dict[str, Any]: ...


class Embedder(Protocol):
    async def embed(self, text: str) -> list[float]: ...


class OpenAICompatible:
    """POSTs to {base_url}/chat/completions and returns the JSON response."""

    def __init__(self, client: httpx.AsyncClient | None = None) -> None:
        self.client = client or httpx.AsyncClient()

    async def chat(self, model: ModelConfig, body: dict[str, Any]) -> dict[str, Any]:
        payload = {**body, "model": model.upstream, "stream": False}
        try:
            resp = await self.client.post(
                f"{model.base_url.rstrip('/')}/chat/completions", json=payload, timeout=model.timeout_s
            )
        except httpx.TimeoutException as e:
            raise UpstreamError(f"{model.name}: timed out after {model.timeout_s}s") from e
        except httpx.HTTPError as e:
            raise UpstreamError(f"{model.name}: {e.__class__.__name__}") from e
        if resp.status_code >= 400:
            raise UpstreamError(f"{model.name}: HTTP {resp.status_code}")
        data = resp.json()
        if not data.get("choices"):
            raise UpstreamError(f"{model.name}: response had no choices")
        return data


class OllamaEmbedder:
    """Embeddings from Ollama's /api/embed endpoint."""

    def __init__(self, model: str, base_url: str, client: httpx.AsyncClient | None = None) -> None:
        self.model, self.base_url = model, base_url.rstrip("/")
        self.client = client or httpx.AsyncClient()

    async def embed(self, text: str) -> list[float]:
        try:
            resp = await self.client.post(
                f"{self.base_url}/api/embed", json={"model": self.model, "input": text}, timeout=30
            )
            resp.raise_for_status()
            return list(resp.json()["embeddings"][0])
        except (httpx.HTTPError, KeyError, IndexError) as e:
            raise UpstreamError(f"embedding failed: {e.__class__.__name__}") from e
