"""Per-key request rate limits (token bucket) and daily token budgets."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import UTC, datetime

from .config import KeyConfig


@dataclass
class Decision:
    allowed: bool
    reason: str = ""  # "rate_limited" or "budget_exceeded"
    retry_after_s: float = 0.0


@dataclass
class _Bucket:
    tokens: float
    updated: float


@dataclass
class Limits:
    keys: dict[str, KeyConfig]
    _buckets: dict[str, _Bucket] = field(default_factory=dict)
    _used: dict[str, int] = field(default_factory=dict)
    _day: str = ""

    @classmethod
    def from_keys(cls, keys: list[KeyConfig]) -> Limits:
        return cls({k.key: k for k in keys})

    def _roll_day(self, now: float) -> None:
        day = datetime.fromtimestamp(now, UTC).strftime("%Y-%m-%d")
        if day != self._day:
            self._day, self._used = day, {}

    def check(self, key: str, now: float | None = None) -> Decision:
        """Take one request from the key's bucket, unless it is out of requests or tokens."""
        now = now if now is not None else time.time()
        cfg = self.keys[key]
        self._roll_day(now)
        if self._used.get(key, 0) >= cfg.daily_token_budget:
            tomorrow = (int(now // 86400) + 1) * 86400
            return Decision(False, "budget_exceeded", round(tomorrow - now, 1))
        rate = cfg.requests_per_minute / 60.0
        b = self._buckets.get(key) or _Bucket(float(cfg.requests_per_minute), now)
        b.tokens = min(float(cfg.requests_per_minute), b.tokens + (now - b.updated) * rate)
        b.updated = now
        self._buckets[key] = b
        if b.tokens < 1:
            return Decision(False, "rate_limited", round((1 - b.tokens) / rate, 2))
        b.tokens -= 1
        return Decision(True)

    def spend(self, key: str, tokens: int, now: float | None = None) -> None:
        """Record tokens used. Budgets are checked before a request and charged after it,
        so one request can take a key slightly over its budget; the next is refused."""
        self._roll_day(now if now is not None else time.time())
        self._used[key] = self._used.get(key, 0) + tokens

    def usage(self) -> list[dict[str, int | str]]:
        """Usage per key. Keys are shown only by a short prefix, never in full."""
        return [
            {
                "key": k.key[:4] + "…",
                "team": k.team,
                "tokens_today": self._used.get(k.key, 0),
                "budget": k.daily_token_budget,
            }
            for k in self.keys.values()
        ]
