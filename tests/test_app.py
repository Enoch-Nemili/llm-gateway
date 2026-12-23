"""The HTTP API end to end, with fake models."""

from __future__ import annotations

from .conftest import AUTH, FakeEmbedder, FakeUpstream, ask, make_config


async def test_auth_and_validation(client_for):
    c = client_for()
    assert (await c.post("/v1/chat/completions", json=ask("hi"))).status_code == 401
    bad_key = await c.post("/v1/chat/completions", json=ask("hi"), headers={"Authorization": "Bearer nope"})
    assert bad_key.json()["error"]["code"] == "invalid_api_key"
    r = await c.post("/v1/chat/completions", content=b"not json", headers=AUTH)
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_json"
    r = await c.post("/v1/chat/completions", json={"messages": []}, headers=AUTH)
    assert r.status_code == 400
    r = await c.post("/v1/chat/completions", json=ask("hi", stream=True), headers=AUTH)
    assert r.json()["error"]["code"] == "stream_unsupported"
    r = await c.post("/v1/chat/completions", json=ask("hi", model="gpt-9"), headers=AUTH)
    assert r.status_code == 404 and r.json()["error"]["code"] == "model_not_found"


async def test_auto_routing_picks_model_by_complexity(client_for):
    up = FakeUpstream()
    c = client_for(upstream=up)
    easy = await c.post("/v1/chat/completions", json=ask("What is the capital of Japan?"), headers=AUTH)
    assert easy.status_code == 200 and easy.headers["x-gateway-model"] == "small"
    assert easy.headers["x-gateway-route"].startswith("auto: complexity")
    hard = await c.post(
        "/v1/chat/completions",
        json=ask("Explain why quicksort degrades and compare the trade-offs with merge sort."),
        headers=AUTH,
    )
    assert hard.headers["x-gateway-model"] == "large"
    named = await c.post("/v1/chat/completions", json=ask("hello", model="large"), headers=AUTH)
    assert named.headers["x-gateway-route"] == "requested" and up.calls[-1] == "large"
    assert (await c.post("/v1/chat/completions", json=ask("hello", model="large"), headers=AUTH)).headers[
        "x-gateway-cache"
    ] == "exact"


async def test_cache_hits_skip_the_model_and_cost_nothing(client_for):
    up = FakeUpstream()
    c = client_for(upstream=up)
    first = await c.post("/v1/chat/completions", json=ask("What is the capital of Japan?"), headers=AUTH)
    assert first.headers["x-gateway-cache"] == "miss"
    again = await c.post("/v1/chat/completions", json=ask("what is the capital of japan?"), headers=AUTH)
    assert again.headers["x-gateway-cache"] == "exact" and len(up.calls) == 1
    para = await c.post("/v1/chat/completions", json=ask("What is the capital of Japan, please?"), headers=AUTH)
    assert para.headers["x-gateway-cache"] == "semantic" and float(para.headers["x-gateway-similarity"]) >= 0.9
    assert para.json()["choices"][0]["message"]["content"] == first.json()["choices"][0]["message"]["content"]
    assert para.json()["id"] != first.json()["id"]
    assert len(up.calls) == 1
    stats = (await c.get("/stats")).json()
    assert stats["totals"]["cache_hits"] == 2 and stats["cache_hit_rate"] == round(2 / 3, 3)
    search = next(u for u in stats["usage"] if u["team"] == "search")
    assert search["tokens_today"] == first.json()["usage"]["total_tokens"] and search["key"] == "k-se…"


async def test_cache_is_skipped_for_sampling_and_tools(client_for):
    up = FakeUpstream()
    c = client_for(upstream=up)
    for _ in range(2):
        r = await c.post("/v1/chat/completions", json=ask("same question", temperature=0.7), headers=AUTH)
        assert r.headers["x-gateway-cache"] == "off"
    r = await c.post("/v1/chat/completions", json=ask("same question", tools=[{"type": "function"}]), headers=AUTH)
    assert r.headers["x-gateway-cache"] == "off"
    assert len(up.calls) == 3


async def test_cache_disabled_and_embedder_down(client_for):
    c = client_for(config=make_config(cache={"enabled": False}))
    r = await c.post("/v1/chat/completions", json=ask("hi"), headers=AUTH)
    assert r.headers["x-gateway-cache"] == "off"
    assert (await c.get("/stats")).json()["cache_entries"] is None
    down = client_for(embedder=FakeEmbedder(fail=True))
    for _ in range(2):
        r = await down.post("/v1/chat/completions", json=ask("hi there"), headers=AUTH)
        assert r.status_code == 200 and r.headers["x-gateway-cache"] == "error"


async def test_fallback_then_circuit_breaker(client_for):
    up = FakeUpstream(failing={"small"})
    c = client_for(upstream=up)
    r = await c.post("/v1/chat/completions", json=ask("capital of Japan?", temperature=0.5), headers=AUTH)
    assert r.status_code == 200 and r.headers["x-gateway-model"] == "large"
    assert r.headers["x-gateway-fallback"] == "true" and up.calls == ["small", "large"]
    for q in ("q two", "q three"):
        await c.post("/v1/chat/completions", json=ask(q, temperature=0.5), headers=AUTH)
    up.calls.clear()
    r = await c.post("/v1/chat/completions", json=ask("q four", temperature=0.5), headers=AUTH)
    assert up.calls == ["large"] and "circuit open" in r.headers["x-gateway-route"]
    assert r.headers["x-gateway-fallback"] == "false"
    metrics = (await c.get("/metrics")).text
    assert 'gateway_fallbacks_total{from_model="small"}' in metrics
    assert 'gateway_upstream_errors_total{model="small"} 3.0' in metrics


async def test_all_models_down_returns_502(client_for):
    c = client_for(upstream=FakeUpstream(failing={"small", "large"}))
    r = await c.post("/v1/chat/completions", json=ask("hi"), headers=AUTH)
    assert r.status_code == 502 and r.json()["error"]["code"] == "upstream_failed"
    assert (await c.get("/stats")).json()["totals"]["errors"] == 1


async def test_rate_limit_and_budget_return_429(client_for):
    c = client_for()
    tiny = {"Authorization": "Bearer k-tiny"}
    r = await c.post("/v1/chat/completions", json=ask(" ".join(["word"] * 25)), headers=tiny)
    assert r.status_code == 200
    r = await c.post("/v1/chat/completions", json=ask("another"), headers=tiny)
    assert r.status_code == 429 and r.json()["error"]["code"] == "budget_exceeded"
    assert int(r.headers["Retry-After"]) >= 1
    c2 = client_for(config=make_config(keys=[{"key": "k-tiny", "team": "t", "requests_per_minute": 1}]))
    assert (await c2.post("/v1/chat/completions", json=ask("x"), headers=tiny)).status_code == 200
    r = await c2.post("/v1/chat/completions", json=ask("y"), headers=tiny)
    assert r.json()["error"]["code"] == "rate_limited"
    assert (await c2.get("/stats")).json()["totals"]["limited"] == 1


async def test_open_mode_without_keys(client_for):
    c = client_for(config=make_config(keys=[]))
    r = await c.post("/v1/chat/completions", json=ask("hi"))
    assert r.status_code == 200
    assert (await c.get("/stats")).json()["recent"][0]["team"] == "anonymous"


async def test_content_parts_are_read(client_for):
    up = FakeUpstream()
    c = client_for(upstream=up)
    body = {"model": "auto", "messages": [{"role": "user", "content": [{"type": "text", "text": "capital of Japan?"}]}]}
    r = await c.post("/v1/chat/completions", json=body, headers=AUTH)
    assert r.status_code == 200 and r.headers["x-gateway-model"] == "small"


async def test_models_metrics_stats_dashboard_health(client_for):
    c = client_for()
    await c.post("/v1/chat/completions", json=ask("hello"), headers=AUTH)
    ids = [m["id"] for m in (await c.get("/v1/models")).json()["data"]]
    assert ids == ["auto", "small", "large"]
    prom = (await c.get("/metrics")).text
    assert 'gateway_requests_total{cache="miss",model="small",status="ok",team="search"} 1.0' in prom
    assert "gateway_request_seconds_bucket" in prom and "gateway_cost_total" in prom
    s = (await c.get("/stats")).json()
    assert s["config"]["models"] == {"small": "llama3.2:3b", "large": "qwen2.5:7b"}
    assert s["per_model"]["small"]["requests"] == 1 and s["p50_s"] is not None
    html = (await c.get("/dashboard")).text
    assert "<title>LLM Gateway</title>" in html and "/stats" in html
    assert (await c.get("/healthz")).json() == {"status": "ok"}
