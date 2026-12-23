"""Routing score, model choice and the circuit breaker."""

from __future__ import annotations

import pytest

from gateway.router import Breaker, choose, complexity

from .conftest import make_config


@pytest.mark.parametrize(
    "text,high",
    [
        ("What is the capital of Japan?", False),
        ("Which SQL keyword reads rows?", False),
        ("Explain why quicksort is O(n^2) in the worst case and compare it with merge sort.", True),
        ("Fix this:\n```python\ndef f(x):\n    return x\n```\nwhy does it fail?", True),
        ("Compare TCP and UDP. What are the trade-offs? When would you pick each?", True),
    ],
)
def test_complexity_separates_easy_and_hard(text, high):
    assert (complexity(text) >= 0.5) is high
    assert 0.0 <= complexity(text) <= 1.0


def test_choose_routes_and_builds_fallback_chain():
    cfg, br = make_config().routing, Breaker()
    easy = choose("auto", "capital of Japan?", cfg, br)
    assert easy.chain == ["small", "large"] and easy.reason.startswith("auto")
    hard = choose("auto", "Explain why and compare the trade-offs of A and B step by step", cfg, br)
    assert hard.chain == ["large", "small"]
    named = choose("large", "hi", cfg, br)
    assert named.chain == ["large", "small"] and named.reason == "requested" and named.score is None
    no_fb = choose("small", "hi", cfg.model_copy(update={"fallback": False}), br)
    assert no_fb.chain == ["small"]
    off = choose("auto", "hi", cfg.model_copy(update={"enabled": False}), br)
    assert off.chain[0] == "large"


def test_breaker_opens_then_recovers():
    br = Breaker(failures=2, cooldown_s=10)
    br.record("small", ok=False, now=0)
    assert br.available("small", now=1)
    br.record("small", ok=False, now=1)
    assert not br.available("small", now=5)
    assert br.available("small", now=12)
    br.record("small", ok=True)
    cfg = make_config().routing
    live = Breaker(failures=2, cooldown_s=60)
    live.record("small", ok=False)
    live.record("small", ok=False)
    r = choose("small", "hi", cfg, live)
    assert r.chain == ["large"] and "circuit open" in r.reason
