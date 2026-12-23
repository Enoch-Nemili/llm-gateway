"""The semantic cache."""

from __future__ import annotations

from gateway.cache import SemanticCache, namespace, normalise

from .conftest import FakeEmbedder


def test_normalise_and_namespace():
    assert normalise("  What IS\n this ") == "what is this"
    a = [{"role": "system", "content": "be brief"}, {"role": "user", "content": "q"}]
    b = [{"role": "system", "content": "be long"}, {"role": "user", "content": "q"}]
    assert namespace("auto", a) != namespace("auto", b)
    assert namespace("auto", a) != namespace("large", a)
    assert namespace("auto", a) == namespace("auto", [a[0], {"role": "user", "content": "other"}])


async def test_cache_exact_semantic_miss_and_isolation():
    emb = FakeEmbedder()
    c = SemanticCache(emb, similarity=0.8)
    first = await c.lookup("ns", "what is the capital of japan")
    assert first.kind == "miss" and first.similarity is None
    c.store("ns", "what is the capital of japan", first.vector, {"a": 1}, now=0)
    exact = await c.lookup("ns", "What is the  capital of Japan", now=1)
    assert exact.kind == "exact" and exact.response == {"a": 1}
    calls = emb.calls
    sem = await c.lookup("ns", "what is the capital of japan please", now=1)
    assert sem.kind == "semantic" and 0.8 <= sem.similarity < 1 and emb.calls == calls + 1
    other = await c.lookup("ns", "how do I bake bread at home", now=1)
    assert other.kind == "miss" and other.similarity is not None
    elsewhere = await c.lookup("other-ns", "what is the capital of japan", now=1)
    assert elsewhere.kind == "miss"


async def test_cache_ttl_eviction_and_embed_failure():
    c = SemanticCache(FakeEmbedder(), similarity=0.8, ttl_s=10, max_entries=2)
    for i, t in enumerate(["alpha beta", "gamma delta", "epsilon zeta"]):
        look = await c.lookup("ns", t, now=0)
        c.store("ns", t, look.vector, {"i": i}, now=0)
    assert len(c) == 2
    assert (await c.lookup("ns", "alpha beta", now=1)).kind == "miss"  # evicted (oldest)
    assert (await c.lookup("ns", "gamma delta", now=11)).kind == "miss"  # expired
    broken = SemanticCache(FakeEmbedder(fail=True))
    look = await broken.lookup("ns", "anything")
    assert look.kind == "error"
    broken.store("ns", "anything", look.vector, {"x": 1})
    assert len(broken) == 0
