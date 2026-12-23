"""Load test: replay a workload through the gateway and score speed, cost and correctness.

Run it once per gateway configuration (e.g. everything on the large model, then routing,
then routing + cache) and compare the saved results with ``llm-gateway report``.
Correctness is a keyword check per request (see ``loadtest/workload.yaml``), so a
setting that is faster but gives wrong answers shows up as such.
"""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Any

import httpx
import yaml


def load_workload(path: str | Path) -> list[dict[str, Any]]:
    items = yaml.safe_load(Path(path).read_text(encoding="utf-8"))["requests"]
    ids = [i["id"] for i in items]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate request ids in workload")
    known = set(ids)
    for i in items:
        ref = i.get("same_as") or i.get("looks_like")
        if i["kind"] != "base" and ref not in known:
            raise ValueError(f"{i['id']}: refers to unknown id {ref!r}")
    return items


def correct(text: str, expect_any: list[str]) -> bool:
    low = text.lower()
    return any(e.lower() in low for e in expect_any)


def _pct(vals: list[float], q: float) -> float | None:
    if not vals:
        return None
    s = sorted(vals)
    return round(s[min(len(s) - 1, int(q * len(s)))], 3)


def summarize(rows: list[dict[str, Any]], cost_per_1k: dict[str, float], large: str = "large") -> dict[str, Any]:
    ok = [r for r in rows if r["status"] == 200]
    hits = [r for r in ok if r["cache"] in ("exact", "semantic")]
    by_model: dict[str, int] = {}
    for r in ok:
        if r["cache"] not in ("exact", "semantic"):
            by_model[r["model"]] = by_model.get(r["model"], 0) + 1
    called = [r for r in ok if r["cache"] not in ("exact", "semantic")]
    cost = sum(r["tokens"] / 1000 * cost_per_1k.get(r["model"], 0.0) for r in called)
    should_hit = [r for r in ok if r["kind"] in ("paraphrase", "repeat")]
    near = [r for r in ok if r["kind"] == "near_miss"]
    routed = [r for r in called if r["kind"] == "base"]
    # What the router decided, from its explanation header, separately from which model
    # finally answered (a timeout can push a request to the fallback model).
    decided = [r for r in rows if r["kind"] == "base" and r.get("route", "").startswith("auto")]

    def rate(n: int, d: int) -> float | None:
        return round(n / d, 3) if d else None

    return {
        "requests": len(rows),
        "errors": len(rows) - len(ok),
        "correct": rate(sum(r["correct"] for r in ok), len(ok)),
        "correct_easy": rate(
            sum(r["correct"] for r in ok if r["level"] == "easy"), sum(r["level"] == "easy" for r in ok)
        ),
        "correct_hard": rate(
            sum(r["correct"] for r in ok if r["level"] == "hard"), sum(r["level"] == "hard" for r in ok)
        ),
        "p50_s": _pct([r["latency_s"] for r in ok], 0.5),
        "p95_s": _pct([r["latency_s"] for r in ok], 0.95),
        "model_calls": by_model,
        "large_model_calls": by_model.get(large, 0),
        "tokens": sum(r["tokens"] for r in called),
        "notional_cost": round(cost, 4),
        "cache_hits": len(hits),
        "cache_hit_rate_on_repeats_and_paraphrases": rate(
            sum(r["cache"] in ("exact", "semantic") for r in should_hit), len(should_hit)
        ),
        "wrong_cache_hits": sum(r["cache"] in ("exact", "semantic") for r in near),
        "near_misses": len(near),
        "fallbacks": sum(bool(r.get("fallback")) for r in ok),
        "circuit_open_skips": sum("circuit open" in r.get("route", "") for r in rows),
        "router_chose_large_for_hard": rate(
            sum(">=" in r["route"] for r in decided if r["level"] == "hard"), sum(r["level"] == "hard" for r in decided)
        ),
        "router_chose_small_for_easy": rate(
            sum("<" in r["route"] for r in decided if r["level"] == "easy"), sum(r["level"] == "easy" for r in decided)
        ),
        "hard_sent_to_large": rate(
            sum(r["model"] == large for r in routed if r["level"] == "hard"), sum(r["level"] == "hard" for r in routed)
        ),
        "easy_sent_to_small": rate(
            sum(r["model"] != large for r in routed if r["level"] == "easy"), sum(r["level"] == "easy" for r in routed)
        ),
    }


async def _one(client: httpx.AsyncClient, url: str, key: str, model: str, item: dict[str, Any]) -> dict[str, Any]:
    start = time.perf_counter()
    try:
        resp = await client.post(
            f"{url}/v1/chat/completions",
            headers={"Authorization": f"Bearer {key}"},
            json={"model": model, "temperature": 0, "messages": [{"role": "user", "content": item["prompt"]}]},
            timeout=300,
        )
        status = resp.status_code
        data = resp.json() if status == 200 else {}
    except httpx.HTTPError:
        status, data, resp = 0, {}, None
    text = (data.get("choices") or [{}])[0].get("message", {}).get("content", "") if data else ""
    h = resp.headers if resp is not None else {}
    return {
        "id": item["id"],
        "kind": item["kind"],
        "level": item["level"],
        "status": status,
        "latency_s": round(time.perf_counter() - start, 3),
        "model": h.get("x-gateway-model", "-"),
        "cache": h.get("x-gateway-cache", "-"),
        "similarity": h.get("x-gateway-similarity"),
        "route": h.get("x-gateway-route", ""),
        "fallback": h.get("x-gateway-fallback") == "true",
        "tokens": int((data.get("usage") or {}).get("total_tokens", 0)) if data else 0,
        "correct": correct(text, item["expect_any"]),
        "answer": text[:400],
    }


async def run(
    url: str,
    key: str,
    workload: str,
    label: str,
    model: str,
    concurrency: int,
    out: str,
    client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    items = load_workload(workload)
    own = client is None
    client = client or httpx.AsyncClient()
    sem = asyncio.Semaphore(concurrency)

    async def go(item: dict[str, Any]) -> dict[str, Any]:
        async with sem:
            return await _one(client, url, key, model, item)

    started = time.perf_counter()
    # Base questions first, so later repeats and paraphrases can find them in the cache.
    rows = list(await asyncio.gather(*(go(i) for i in items if i["kind"] == "base")))
    rows += list(await asyncio.gather(*(go(i) for i in items if i["kind"] != "base")))
    wall = round(time.perf_counter() - started, 1)
    stats = (await client.get(f"{url}/stats", timeout=30)).json()
    if own:
        await client.aclose()
    summary = summarize(rows, stats["config"].get("cost_per_1k_tokens", {}))
    summary.update(label=label, requested_model=model, concurrency=concurrency, wall_s=wall, gateway=stats["config"])
    Path(out).mkdir(parents=True, exist_ok=True)
    path = Path(out) / f"{label.replace('+', '-').replace(' ', '-')}.json"
    path.write_text(json.dumps({"summary": summary, "rows": rows}, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "gateway"}, indent=2))
    print(f"saved {path}")
    return summary


def report(paths: list[str]) -> str:
    """Markdown table comparing saved load-test runs."""
    runs = [json.loads(Path(p).read_text(encoding="utf-8"))["summary"] for p in paths]

    def pct(v: float | None) -> str:
        return "–" if v is None else f"{v:.0%}"

    def sec(v: float | None) -> str:
        return "–" if v is None else f"{v:.2f} s"

    rows = [
        ("Correct answers", lambda s: pct(s["correct"])),
        ("Correct: easy / hard", lambda s: f"{pct(s['correct_easy'])} / {pct(s['correct_hard'])}"),
        ("Latency p50 / p95", lambda s: f"{sec(s['p50_s'])} / {sec(s['p95_s'])}"),
        ("Wall time, whole workload", lambda s: f"{s['wall_s']} s"),
        ("Large-model calls", lambda s: f"{s['large_model_calls']}/{s['requests']}"),
        ("Tokens used by models (prompt + answer)", lambda s: f"{s['tokens']:,}"),
        ("Notional cost", lambda s: f"{s['notional_cost']:.3f}"),
        ("Cache hits on repeats + paraphrases", lambda s: pct(s["cache_hit_rate_on_repeats_and_paraphrases"])),
        ("Wrong cache hits (near misses served from cache)", lambda s: f"{s['wrong_cache_hits']}/{s['near_misses']}"),
        (
            "Router decision: hard → large, easy → small",
            lambda s: f"{pct(s.get('router_chose_large_for_hard'))}, {pct(s.get('router_chose_small_for_easy'))}",
        ),
        ("Hard prompts actually served by large", lambda s: pct(s["hard_sent_to_large"])),
        (
            "Fallbacks / circuit-open skips",
            lambda s: f"{s.get('fallbacks', 0)} / {s.get('circuit_open_skips', 0)}",
        ),
        ("Errors", lambda s: str(s["errors"])),
    ]
    out = ["| | " + " | ".join(r["label"] for r in runs) + " |", "|---" * (len(runs) + 1) + "|"]
    out += [f"| {name} | " + " | ".join(fn(r) for r in runs) + " |" for name, fn in rows]
    return "\n".join(out)


async def sweep(embedder: Any, workload: str, thresholds: list[float]) -> dict[str, Any]:
    """Similarity of every should-hit pair and near-miss pair, and hit rates per threshold.

    Needs only the embedding model, not the chat models, so it is cheap to run.
    """
    from .cache import _unit, normalise

    items = {i["id"]: i for i in load_workload(workload)}
    pairs = []
    for i in items.values():
        ref = i.get("same_as") or i.get("looks_like")
        if ref:
            a = _unit(await embedder.embed(normalise(items[ref]["prompt"])))
            b = _unit(await embedder.embed(normalise(i["prompt"])))
            pairs.append({"id": i["id"], "kind": i["kind"], "of": ref, "similarity": round(float((a * b).sum()), 4)})
    good = [p for p in pairs if p["kind"] == "paraphrase"]
    bad = [p for p in pairs if p["kind"] == "near_miss"]
    table = [
        {
            "threshold": t,
            "paraphrases_hit": sum(p["similarity"] >= t for p in good),
            "paraphrases": len(good),
            "near_misses_wrongly_hit": sum(p["similarity"] >= t for p in bad),
            "near_misses": len(bad),
        }
        for t in thresholds
    ]
    return {"pairs": pairs, "table": table}
