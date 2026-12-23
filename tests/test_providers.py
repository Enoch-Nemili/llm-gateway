"""HTTP calls to the model server and the embedding model."""

from __future__ import annotations

import json

import httpx
import pytest

from gateway.config import ModelConfig
from gateway.providers import OllamaEmbedder, OpenAICompatible, UpstreamError


def _model() -> ModelConfig:
    return ModelConfig(name="small", upstream="llama3.2:3b", base_url="http://ollama/v1", timeout_s=1)


async def test_openai_compatible_success_and_failures():
    seen = {}

    def ok(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        seen["url"] = str(request.url)
        return httpx.Response(200, json={"choices": [{"message": {"content": "hi"}}], "usage": {}})

    up = OpenAICompatible(httpx.AsyncClient(transport=httpx.MockTransport(ok)))
    data = await up.chat(_model(), {"model": "auto", "messages": [], "stream": True})
    assert data["choices"][0]["message"]["content"] == "hi"
    assert seen["body"]["model"] == "llama3.2:3b" and seen["body"]["stream"] is False
    assert seen["url"] == "http://ollama/v1/chat/completions"

    cases = {
        "500": lambda r: httpx.Response(500),
        "empty": lambda r: httpx.Response(200, json={"choices": []}),
    }
    for handler in cases.values():
        bad = OpenAICompatible(httpx.AsyncClient(transport=httpx.MockTransport(handler)))
        with pytest.raises(UpstreamError):
            await bad.chat(_model(), {"messages": []})

    def slow(request):
        raise httpx.ReadTimeout("slow", request=request)

    def down(request):
        raise httpx.ConnectError("refused", request=request)

    for handler, msg in ((slow, "timed out"), (down, "ConnectError")):
        up = OpenAICompatible(httpx.AsyncClient(transport=httpx.MockTransport(handler)))
        with pytest.raises(UpstreamError, match=msg):
            await up.chat(_model(), {"messages": []})


async def test_ollama_embedder():
    def ok(request):
        assert json.loads(request.content) == {"model": "nomic-embed-text", "input": "hello"}
        return httpx.Response(200, json={"embeddings": [[0.1, 0.2]]})

    emb = OllamaEmbedder("nomic-embed-text", "http://ollama/", httpx.AsyncClient(transport=httpx.MockTransport(ok)))
    assert await emb.embed("hello") == [0.1, 0.2]
    broken = OllamaEmbedder(
        "m", "http://o", httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(404)))
    )
    with pytest.raises(UpstreamError):
        await broken.embed("x")
