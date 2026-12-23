"""The FastAPI app: an OpenAI-compatible /v1/chat/completions in front of several models."""

from __future__ import annotations

import copy
import time
import uuid
from importlib import resources
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from .cache import SemanticCache, namespace
from .config import GatewayConfig
from .limits import Limits
from .metrics import Metrics, Stats
from .providers import Embedder, OllamaEmbedder, OpenAICompatible, Upstream, UpstreamError
from .router import Breaker, choose


def _error(status: int, message: str, code: str, headers: dict[str, str] | None = None) -> JSONResponse:
    return JSONResponse(
        {"error": {"message": message, "type": "gateway_error", "code": code}}, status_code=status, headers=headers
    )


def _text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):  # OpenAI "content parts"
        return " ".join(p.get("text", "") for p in content if isinstance(p, dict))
    return ""


def create_app(config: GatewayConfig, upstream: Upstream | None = None, embedder: Embedder | None = None) -> FastAPI:
    app = FastAPI(title="LLM Gateway", version="0.1.0")
    upstream = upstream or OpenAICompatible()
    limits = Limits.from_keys(config.keys)
    breaker = Breaker(config.routing.breaker_failures, config.routing.breaker_cooldown_s)
    metrics, stats = Metrics(), Stats()
    cache = None
    if config.cache.enabled:
        cache = SemanticCache(
            embedder or OllamaEmbedder(config.cache.embed_model, config.cache.embed_url),
            similarity=config.cache.similarity,
            ttl_s=config.cache.ttl_s,
            max_entries=config.cache.max_entries,
        )
    app.state.cache, app.state.limits, app.state.breaker, app.state.stats = cache, limits, breaker, stats

    @app.post("/v1/chat/completions")
    async def chat(request: Request) -> Response:
        start = time.perf_counter()
        auth = request.headers.get("authorization", "")
        key = auth.removeprefix("Bearer ").strip()
        if config.keys:
            if key not in limits.keys:
                return _error(401, "invalid or missing API key", "invalid_api_key")
            team = limits.keys[key].team
            decision = limits.check(key)
            if not decision.allowed:
                stats.record(team=team, model="-", status=decision.reason, latency_s=0.0)
                metrics.requests.labels(team, "-", "none", decision.reason).inc()
                return _error(
                    429,
                    "daily token budget used up" if decision.reason == "budget_exceeded" else "too many requests",
                    decision.reason,
                    {"Retry-After": str(int(decision.retry_after_s) + 1)},
                )
        else:
            team = "anonymous"

        try:
            body = await request.json()
        except ValueError:
            return _error(400, "body must be JSON", "invalid_json")
        messages = body.get("messages")
        if not isinstance(messages, list) or not messages:
            return _error(400, "messages must be a non-empty list", "invalid_request")
        if body.get("stream"):
            return _error(400, "streaming is not supported yet", "stream_unsupported")
        requested = body.get("model") or "auto"
        if requested != "auto" and config.model(requested) is None:
            return _error(404, f"unknown model {requested!r}; use one of /v1/models", "model_not_found")
        last = _text(messages[-1].get("content"))
        route = choose(requested, last, config.routing, breaker)

        # --- cache ---
        cacheable = cache is not None and body.get("temperature") in (None, 0, 0.0) and not body.get("tools")
        lookup = None
        if cacheable and cache is not None:
            ns = namespace(requested, messages)
            lookup = await cache.lookup(ns, last)
            if lookup.response is not None:
                resp = copy.deepcopy(lookup.response)
                resp["id"] = f"chatcmpl-{uuid.uuid4().hex[:12]}"
                served = resp.get("x_gateway_model", route.chain[0])
                latency = time.perf_counter() - start
                metrics.requests.labels(team, served, lookup.kind, "ok").inc()
                metrics.latency.labels(served, lookup.kind).observe(latency)
                saved = resp.get("usage", {}).get("total_tokens", 0)
                stats.record(
                    team=team,
                    model=served,
                    cache=lookup.kind,
                    status="ok",
                    latency_s=round(latency, 4),
                    tokens=0,
                    tokens_saved=saved,
                    similarity=lookup.similarity,
                    route=route.reason,
                )
                return JSONResponse(
                    resp,
                    headers={
                        "x-gateway-cache": lookup.kind,
                        "x-gateway-model": served,
                        "x-gateway-similarity": str(lookup.similarity),
                        "x-gateway-route": route.reason,
                    },
                )

        # --- call models, falling back down the chain ---
        last_error = ""
        for i, name in enumerate(route.chain):
            model = config.model(name)
            assert model is not None
            try:
                data = await upstream.chat(model, body)
            except UpstreamError as e:
                breaker.record(name, ok=False)
                metrics.upstream_errors.labels(name).inc()
                last_error = str(e)
                continue
            breaker.record(name, ok=True)
            fallback = i > 0
            if fallback:
                metrics.fallbacks.labels(route.chain[0]).inc()
            usage = data.get("usage") or {}
            p_tok = int(usage.get("prompt_tokens", 0))
            c_tok = int(usage.get("completion_tokens", 0))
            total = int(usage.get("total_tokens", p_tok + c_tok))
            if key in limits.keys:
                limits.spend(key, total)
            metrics.tokens.labels(team, name, "prompt").inc(p_tok)
            metrics.tokens.labels(team, name, "completion").inc(c_tok)
            metrics.cost.labels(team, name).inc(total / 1000 * model.cost_per_1k_tokens)
            data["x_gateway_model"] = name
            cache_kind = lookup.kind if lookup else "off"
            if cacheable and cache is not None and lookup is not None:
                cache.store(namespace(requested, messages), last, lookup.vector, data)
            latency = time.perf_counter() - start
            metrics.requests.labels(team, name, cache_kind, "ok").inc()
            metrics.latency.labels(name, cache_kind).observe(latency)
            stats.record(
                team=team,
                model=name,
                cache=cache_kind,
                status="ok",
                latency_s=round(latency, 4),
                tokens=total,
                fallback=fallback,
                route=route.reason,
                score=route.score,
            )
            return JSONResponse(
                data,
                headers={
                    "x-gateway-cache": cache_kind,
                    "x-gateway-model": name,
                    "x-gateway-route": route.reason,
                    "x-gateway-fallback": "true" if fallback else "false",
                },
            )

        latency = time.perf_counter() - start
        metrics.requests.labels(team, route.chain[0], "none", "error").inc()
        stats.record(team=team, model=route.chain[0], status="error", latency_s=round(latency, 4), error=last_error)
        return _error(502, f"all models failed: {last_error}", "upstream_failed")

    @app.get("/v1/models")
    async def models() -> dict[str, Any]:
        names = ["auto"] + [m.name for m in config.models]
        return {"object": "list", "data": [{"id": n, "object": "model", "owned_by": "gateway"} for n in names]}

    @app.get("/metrics")
    async def prom() -> Response:
        return Response(generate_latest(metrics.registry), media_type=CONTENT_TYPE_LATEST)

    @app.get("/stats")
    async def stats_view() -> dict[str, Any]:
        return {
            **stats.summary(),
            "usage": limits.usage(),
            "cache_entries": len(cache) if cache is not None else None,
            "config": {
                "routing": config.routing.enabled,
                "threshold": config.routing.threshold,
                "cache": config.cache.enabled,
                "similarity": config.cache.similarity,
                "models": {m.name: m.upstream for m in config.models},
                "cost_per_1k_tokens": {m.name: m.cost_per_1k_tokens for m in config.models},
            },
        }

    @app.get("/dashboard", response_class=HTMLResponse)
    async def dashboard() -> str:
        return resources.files("gateway").joinpath("dashboard.html").read_text(encoding="utf-8")

    @app.get("/healthz")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app
