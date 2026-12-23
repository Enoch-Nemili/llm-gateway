"""Rate limits and token budgets."""

from __future__ import annotations

from gateway.limits import Limits

from .conftest import make_config


def test_rate_limit_refills_over_time():
    lim = Limits.from_keys(make_config().keys)
    assert lim.check("k-tiny", now=0).allowed
    assert lim.check("k-tiny", now=0).allowed
    d = lim.check("k-tiny", now=0)
    assert not d.allowed and d.reason == "rate_limited" and d.retry_after_s == 30.0
    assert lim.check("k-tiny", now=31).allowed


def test_budget_blocks_until_next_day():
    lim = Limits.from_keys(make_config().keys)
    day0 = 1_800_000_000.0
    assert lim.check("k-tiny", now=day0).allowed
    lim.spend("k-tiny", 40, now=day0)
    d = lim.check("k-tiny", now=day0 + 60)
    assert not d.allowed and d.reason == "budget_exceeded" and d.retry_after_s > 0
    assert lim.check("k-tiny", now=day0 + 86400).allowed
    usage = lim.usage()
    assert [u["team"] for u in usage] == ["search", "tiny"]  # one row per key, even with the same prefix
    assert all(u["key"].endswith("…") and len(u["key"]) == 5 for u in usage)  # never the full key
