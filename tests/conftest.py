"""Fakes for the model server and the embedding model, so tests need no Ollama."""

from __future__ import annotations

import hashlib
import re
from typing import Any

import httpx
import pytest

from gateway.config import GatewayConfig
from gateway.providers import UpstreamError


class FakeUpstream:
    def __init__(self, failing: set[str] | None = None) -> None:
        self.failing = failing or set()
        self.calls: list[str] = []

    async def chat(self, model, body: dict[str, Any]) -> dict[str, Any]:
        self.calls.append(model.name)
        if model.name in self.failing:
            raise UpstreamError(f"{model.name}: HTTP 500")
        from gateway.app import _text

        last = _text(body["messages"][-1]["content"])
        text = f"[{model.name}] answer to: {last}"
        n = len(last.split())
        return {
            "id": "x",
            "object": "chat.completion",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": n, "completion_tokens": 10, "total_tokens": n + 10},
        }


class FakeEmbedder:
    """Bag-of-words vectors: same words give similarity 1, shared words give partial overlap."""

    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.calls = 0

    async def embed(self, text: str) -> list[float]:
        self.calls += 1
        if self.fail:
            raise UpstreamError("embedding failed")
        v = [0.0] * 256
        for w in re.findall(r"[a-z0-9]+", text.lower()):
            v[int(hashlib.md5(w.encode()).hexdigest(), 16) % 256] += 1.0
        return v


def make_config(**over: Any) -> GatewayConfig:
    raw: dict[str, Any] = {
        "models": [
            {"name": "small", "upstream": "llama3.2:3b", "tier": "small", "cost_per_1k_tokens": 0.1},
            {"name": "large", "upstream": "qwen2.5:7b", "tier": "large", "cost_per_1k_tokens": 0.6},
        ],
        "keys": [
            {"key": "k-search", "team": "search", "requests_per_minute": 100, "daily_token_budget": 100_000},
            {"key": "k-tiny", "team": "tiny", "requests_per_minute": 2, "daily_token_budget": 30},
        ],
        "cache": {"similarity": 0.9},
    }
    for k, v in over.items():
        raw[k] = v if not isinstance(v, dict) else {**raw.get(k, {}), **v}
    return GatewayConfig.model_validate(raw)


@pytest.fixture
def upstream() -> FakeUpstream:
    return FakeUpstream()


@pytest.fixture
def embedder() -> FakeEmbedder:
    return FakeEmbedder()


@pytest.fixture
def client_for():
    def make(config: GatewayConfig | None = None, upstream=None, embedder=None) -> httpx.AsyncClient:
        from gateway.app import create_app

        app = create_app(config or make_config(), upstream or FakeUpstream(), embedder or FakeEmbedder())
        c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://gw")
        c.app = app  # type: ignore[attr-defined]
        return c

    return make


def ask(text: str, model: str = "auto", **extra: Any) -> dict[str, Any]:
    return {"model": model, "messages": [{"role": "user", "content": text}], **extra}


AUTH = {"Authorization": "Bearer k-search"}
