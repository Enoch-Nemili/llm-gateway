"""The load test against a fake-backed gateway, the report and the cache sweep."""

from __future__ import annotations

import json

import httpx
import pytest

from gateway.loadtest import correct, load_workload, report, run, summarize, sweep

from .conftest import FakeEmbedder, FakeUpstream, make_config

WORKLOAD = "loadtest/workload.yaml"


def test_workload_is_consistent():
    items = load_workload(WORKLOAD)
    kinds = [i["kind"] for i in items]
    assert kinds.count("base") == 16 and kinds.count("near_miss") == 8
    assert kinds.count("paraphrase") == 10 and kinds.count("repeat") == 4
    for i in items:
        if i["kind"] == "repeat":
            assert i["prompt"] == next(b["prompt"] for b in items if b["id"] == i["same_as"])


def test_workload_validation(tmp_path):
    p = tmp_path / "w.yaml"
    p.write_text(
        "requests:\n"
        "  - {id: a, kind: base, level: easy, prompt: x, expect_any: [x]}\n"
        "  - {id: a, kind: base, level: easy, prompt: y, expect_any: [y]}\n"
    )
    with pytest.raises(ValueError, match="duplicate"):
        load_workload(p)
    p.write_text("requests:\n  - {id: b, kind: paraphrase, same_as: zzz, level: easy, prompt: x, expect_any: [x]}\n")
    with pytest.raises(ValueError, match="unknown id"):
        load_workload(p)


def test_correct_is_case_insensitive_any_match():
    assert correct("The capital is TOKYO.", ["tokyo"])
    assert not correct("Kyoto", ["tokyo", "edo"])


async def test_run_and_report_against_fake_gateway(tmp_path):
    from gateway.app import create_app

    app = create_app(make_config(), FakeUpstream(), FakeEmbedder())
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://gw")
    s = await run("http://gw", "k-search", WORKLOAD, "routing+cache", "auto", 4, str(tmp_path), client=client)
    assert s["requests"] == 38 and s["errors"] == 0
    assert s["hard_sent_to_large"] == 1.0 and s["easy_sent_to_small"] == 1.0
    assert s["router_chose_large_for_hard"] == 1.0 and s["router_chose_small_for_easy"] == 1.0
    assert s["fallbacks"] == 0 and s["circuit_open_skips"] == 0
    assert s["cache_hit_rate_on_repeats_and_paraphrases"] >= round(4 / 14, 3)  # the 4 exact repeats always hit
    assert s["wrong_cache_hits"] >= 1  # bag-of-words embeddings confuse look-alikes: exactly what the sweep measures
    assert s["notional_cost"] > 0 and s["model_calls"]["large"] >= 8
    saved = tmp_path / "routing-cache.json"
    data = json.loads(saved.read_text())
    assert len(data["rows"]) == 38 and data["summary"]["label"] == "routing+cache"

    app2 = create_app(make_config(cache={"enabled": False}), FakeUpstream(), FakeEmbedder())
    c2 = httpx.AsyncClient(transport=httpx.ASGITransport(app=app2), base_url="http://gw")
    await run("http://gw", "k-search", WORKLOAD, "all-large", "large", 4, str(tmp_path), client=c2)
    table = report([str(tmp_path / "all-large.json"), str(saved)])
    assert table.splitlines()[0] == "| | all-large | routing+cache |"
    assert "| Large-model calls | 38/38 |" in table
    assert "Wrong cache hits" in table


def test_summarize_handles_errors_and_empty():
    rows = [
        {
            "id": "a",
            "kind": "base",
            "level": "easy",
            "status": 0,
            "latency_s": 1.0,
            "model": "-",
            "cache": "-",
            "tokens": 0,
            "correct": False,
        }
    ]
    s = summarize(rows, {})
    assert s["errors"] == 1 and s["correct"] is None and s["p50_s"] is None


async def test_sweep_counts_matches_per_threshold():
    result = await sweep(FakeEmbedder(), WORKLOAD, [0.5, 0.99])
    low, high = result["table"]
    assert low["paraphrases"] == 10 and low["near_misses"] == 8
    assert low["paraphrases_hit"] >= high["paraphrases_hit"]
    assert low["near_misses_wrongly_hit"] >= high["near_misses_wrongly_hit"]
    assert all(-1.0 <= p["similarity"] <= 1.0001 for p in result["pairs"])


async def test_fallbacks_are_counted_and_decisions_kept_apart(tmp_path):
    from gateway.app import create_app

    app = create_app(make_config(cache={"enabled": False}), FakeUpstream(failing={"large"}), FakeEmbedder())
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://gw")
    s = await run("http://gw", "k-search", WORKLOAD, "large-down", "auto", 1, str(tmp_path), client=client)
    assert s["errors"] == 0
    assert s["router_chose_large_for_hard"] == 1.0  # the router still decided correctly...
    assert s["hard_sent_to_large"] == 0.0  # ...but the large model never answered
    assert s["fallbacks"] >= 3 and s["circuit_open_skips"] > 0
    table = report([str(tmp_path / "large-down.json")])
    assert "| Fallbacks / circuit-open skips |" in table
