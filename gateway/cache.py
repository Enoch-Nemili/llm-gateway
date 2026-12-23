"""Semantic cache: reuse an answer when a new prompt means the same as an earlier one.

A hit is an exact match after normalising whitespace and case, or an embedding whose
cosine similarity to a stored prompt is at least ``similarity``. Entries are kept per
namespace (requested model + system prompt + earlier turns), so the same question in a
different conversation or for a different model never shares an answer.

The risk of a semantic cache is a *wrong* hit: two prompts that look alike but need
different answers ("fee for the Travel card?" vs "fee for the Cash card?"). The load
test measures that rate at several thresholds instead of assuming it away.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any

import numpy as np

from .providers import Embedder, UpstreamError


def normalise(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def namespace(requested_model: str, messages: list[dict[str, Any]]) -> str:
    """Everything except the final user message decides which answers may be shared."""
    context = [requested_model] + [[m.get("role"), m.get("content")] for m in messages[:-1]]
    return hashlib.sha256(json.dumps(context, sort_keys=True).encode()).hexdigest()[:16]


@dataclass
class Entry:
    text: str
    vector: np.ndarray
    response: dict[str, Any]
    created: float


@dataclass
class Lookup:
    response: dict[str, Any] | None
    kind: str  # "exact", "semantic", "miss" or "error"
    similarity: float | None = None
    matched: str | None = None
    vector: np.ndarray | None = None


class SemanticCache:
    def __init__(
        self, embedder: Embedder, similarity: float = 0.92, ttl_s: float = 3600.0, max_entries: int = 5000
    ) -> None:
        self.embedder = embedder
        self.similarity = similarity
        self.ttl_s = ttl_s
        self.max_entries = max_entries
        self._entries: OrderedDict[tuple[str, str], Entry] = OrderedDict()

    def __len__(self) -> int:
        return len(self._entries)

    def _fresh(self, e: Entry, now: float) -> bool:
        return now - e.created < self.ttl_s

    async def lookup(self, ns: str, text: str, now: float | None = None) -> Lookup:
        now = now if now is not None else time.time()
        norm = normalise(text)
        exact = self._entries.get((ns, norm))
        if exact and self._fresh(exact, now):
            self._entries.move_to_end((ns, norm))
            return Lookup(exact.response, "exact", 1.0, exact.text, exact.vector)
        try:
            vec = _unit(await self.embedder.embed(norm))
        except UpstreamError:
            return Lookup(None, "error")
        best: tuple[float, tuple[str, str]] | None = None
        for key, e in self._entries.items():
            if key[0] != ns or not self._fresh(e, now) or e.vector.shape != vec.shape:
                continue
            sim = float(np.dot(vec, e.vector))
            if best is None or sim > best[0]:
                best = (sim, key)
        if best and best[0] >= self.similarity:
            hit = self._entries[best[1]]
            self._entries.move_to_end(best[1])
            return Lookup(hit.response, "semantic", round(best[0], 4), hit.text, vec)
        return Lookup(None, "miss", round(best[0], 4) if best else None, None, vec)

    def store(
        self, ns: str, text: str, vector: np.ndarray | None, response: dict[str, Any], now: float | None = None
    ) -> None:
        if vector is None:  # embedding failed: don't cache what we can't match semantically
            return
        key = (ns, normalise(text))
        self._entries[key] = Entry(normalise(text), vector, response, now if now is not None else time.time())
        self._entries.move_to_end(key)
        while len(self._entries) > self.max_entries:
            self._entries.popitem(last=False)


def _unit(v: list[float]) -> np.ndarray:
    a = np.asarray(v, dtype=np.float32)
    n = float(np.linalg.norm(a))
    return a / n if n else a
