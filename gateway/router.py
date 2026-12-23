"""Pick a model for each request, and fall back when one fails.

Routing is a cheap heuristic, not a model: it scores how demanding a prompt looks
(length, code, reasoning words, several questions) and sends high scorers to the large
model. Whether that heuristic is good enough is measured by the load test, which
checks answer quality on routed prompts, not just speed.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

from .config import RoutingConfig

REASONING = re.compile(
    r"\b(why|explain|compare|trade-?offs?|step[- ]by[- ]step|prove|derive|design|analy[sz]e|"
    r"debug|optimi[sz]e|pros and cons|implications?)\b",
    re.I,
)
CODE = re.compile(r"```|\bdef |\bclass |\bfunction\b|;\s*$|\{\s*$", re.M)


def complexity(text: str) -> float:
    """A 0-1 score of how demanding a prompt looks. Higher means use the large model."""
    words = len(text.split())
    score = min(words / 150, 1.0) * 0.4
    if CODE.search(text):
        score += 0.35
    score += min(len(REASONING.findall(text)), 2) * 0.25
    if text.count("?") >= 2:
        score += 0.15
    return round(min(score, 1.0), 3)


@dataclass
class Breaker:
    """Skips a model after repeated failures, then lets it try again after a cooldown."""

    failures: int = 3
    cooldown_s: float = 30.0
    _count: dict[str, int] = field(default_factory=dict)
    _open_until: dict[str, float] = field(default_factory=dict)

    def available(self, name: str, now: float | None = None) -> bool:
        return (now or time.monotonic()) >= self._open_until.get(name, 0.0)

    def record(self, name: str, ok: bool, now: float | None = None) -> None:
        if ok:
            self._count[name] = 0
            return
        self._count[name] = self._count.get(name, 0) + 1
        if self._count[name] >= self.failures:
            self._open_until[name] = (now or time.monotonic()) + self.cooldown_s
            self._count[name] = 0


@dataclass
class Route:
    chain: list[str]  # models to try, in order
    reason: str  # why the first one was chosen
    score: float | None = None


def choose(requested: str, last_user_text: str, cfg: RoutingConfig, breaker: Breaker) -> Route:
    """Decide which models to try for a request.

    ``requested`` is the model the client asked for. "auto" means let the gateway pick;
    a named model is honoured, with the other tier as fallback.
    """
    if requested == "auto" and cfg.enabled:
        score = complexity(last_user_text)
        first = cfg.large if score >= cfg.threshold else cfg.small
        reason = f"auto: complexity {score} {'>=' if first == cfg.large else '<'} {cfg.threshold}"
    else:
        score, first = None, (cfg.large if requested == "auto" else requested)
        reason = "requested"
    chain = [first]
    if cfg.fallback:
        other = cfg.small if first == cfg.large else cfg.large
        if other != first:
            chain.append(other)
    healthy = [m for m in chain if breaker.available(m)]
    if healthy and healthy[0] != first:
        reason += f"; {first} skipped (circuit open)"
    return Route(chain=healthy or chain, reason=reason, score=score)
