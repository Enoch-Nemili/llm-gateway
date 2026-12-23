"""Prometheus metrics, plus a small in-memory summary for the live dashboard."""

from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any

from prometheus_client import CollectorRegistry, Counter, Histogram


class Metrics:
    def __init__(self) -> None:
        self.registry = CollectorRegistry()
        r = self.registry
        self.requests = Counter(
            "gateway_requests_total", "Requests handled", ["team", "model", "cache", "status"], registry=r
        )
        self.tokens = Counter("gateway_tokens_total", "Tokens used", ["team", "model", "kind"], registry=r)
        self.cost = Counter("gateway_cost_total", "Notional cost", ["team", "model"], registry=r)
        self.fallbacks = Counter(
            "gateway_fallbacks_total", "Requests served by a fallback model", ["from_model"], registry=r
        )
        self.upstream_errors = Counter("gateway_upstream_errors_total", "Failed model calls", ["model"], registry=r)
        self.latency = Histogram(
            "gateway_request_seconds",
            "End-to-end latency",
            ["model", "cache"],
            buckets=(0.005, 0.01, 0.05, 0.1, 0.25, 0.5, 1, 2, 4, 8, 16, 32, 64),
            registry=r,
        )


@dataclass
class Stats:
    """The last N requests, summarised for /stats and the dashboard."""

    window: int = 500
    started: float = field(default_factory=time.time)
    recent: deque = field(default_factory=deque)
    totals: dict[str, int] = field(
        default_factory=lambda: {"requests": 0, "cache_hits": 0, "fallbacks": 0, "errors": 0, "limited": 0}
    )

    def record(self, **row: Any) -> None:
        row.setdefault("t", time.time())
        self.recent.append(row)
        while len(self.recent) > self.window:
            self.recent.popleft()
        self.totals["requests"] += 1
        self.totals["cache_hits"] += row.get("cache") in ("exact", "semantic")
        self.totals["fallbacks"] += bool(row.get("fallback"))
        self.totals["errors"] += row.get("status") == "error"
        self.totals["limited"] += row.get("status") in ("rate_limited", "budget_exceeded")

    def summary(self) -> dict[str, Any]:
        rows = list(self.recent)
        ok = [r for r in rows if r.get("status") == "ok"]

        def pct(vals: list[float], q: float) -> float | None:
            if not vals:
                return None
            s = sorted(vals)
            return round(s[min(len(s) - 1, int(q * len(s)))], 4)

        per_model: dict[str, dict[str, Any]] = {}
        for r in ok:
            m = per_model.setdefault(r["model"], {"requests": 0, "tokens": 0, "latencies": []})
            m["requests"] += 1
            m["tokens"] += r.get("tokens", 0)
            m["latencies"].append(r["latency_s"])
        for m in per_model.values():
            lat = m.pop("latencies")
            m["p50_s"], m["p95_s"] = pct(lat, 0.5), pct(lat, 0.95)
        hits = [r for r in ok if r.get("cache") in ("exact", "semantic")]
        return {
            "uptime_s": round(time.time() - self.started, 1),
            "totals": dict(self.totals),
            "window": len(rows),
            "cache_hit_rate": round(len(hits) / len(ok), 3) if ok else None,
            "p50_s": pct([r["latency_s"] for r in ok], 0.5),
            "p95_s": pct([r["latency_s"] for r in ok], 0.95),
            "per_model": per_model,
            "recent": rows[-25:][::-1],
        }
