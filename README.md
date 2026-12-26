<!-- top -->
<a href="https://enoch-nemili.github.io/llm-gateway/"><img src="docs/social-preview.png" alt="LLM Gateway" width="100%"></a>

# LLM Gateway

One front door for many AI models. It sends easy questions to a small model, remembers repeated ones, and tracks what each team spends.

**Result:** half the estimated cost and 44% less time on a 38-request test, with every answer still correct.

**[Open the website](https://enoch-nemili.github.io/llm-gateway/)** · [All my projects](https://enoch-nemili.github.io/)

---

**One OpenAI-compatible endpoint in front of many models, with the controls an internal AI platform needs: routing with fallback, a semantic cache, per-team budgets and rate limits, and live metrics.**

[![CI](https://github.com/Enoch-Nemili/llm-gateway/actions/workflows/ci.yml/badge.svg)](https://github.com/Enoch-Nemili/llm-gateway/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12-blue)
![License](https://img.shields.io/badge/license-MIT-green)

Apps call the gateway exactly as they would call OpenAI, so any OpenAI client works by changing the base URL. Behind it, every model runs locally on [Ollama](https://ollama.com), so nothing here needs a paid API.

```mermaid
flowchart LR
    A[App / OpenAI client] -->|/v1/chat/completions| K{API key<br/>rate limit · budget}
    K -->|429| A
    K --> C{Semantic cache}
    C -->|hit| A
    C -->|miss| R[Router<br/>complexity score]
    R -->|easy| S[small model<br/>llama3.2:3b]
    R -->|hard| L[large model<br/>qwen2.5:7b]
    S -. fails .-> L
    L -. fails .-> S
    S --> A
    L --> A
    K & C & R --> M[(Prometheus /metrics<br/>live /dashboard)]
```

## What it does

| Feature | How it works |
|---|---|
| **Routing** | `model: "auto"` scores each prompt (length, code, reasoning words such as *why*, *compare*, *design*, several questions) and sends hard prompts to the large model and easy ones to the small one. Named models are honoured. |
| **Fallback + circuit breaker** | If a model errors or times out, the request is retried on the other tier. After 3 failures in a row a model is skipped for 30 s, so a dead backend doesn't add a timeout to every request. |
| **Semantic cache** | An exact match after normalising text, or an embedding (`nomic-embed-text`) with cosine similarity of at least 0.92. Cached per namespace (requested model + system prompt + earlier turns), only for deterministic requests (temperature 0 or unset, no tools). If the embedding model is down, the cache steps aside instead of failing the request. |
| **Budgets + rate limits** | Each API key belongs to a team, with a token-bucket request limit and a daily token budget. Over either limit, the gateway returns `429` with `Retry-After`. Cache hits cost no tokens. |
| **Observability** | Prometheus metrics at `/metrics` (requests, tokens, notional cost per team, latency histograms, fallbacks, upstream errors), a JSON summary at `/stats`, and a live dashboard at `/dashboard`. Every response says what happened in `x-gateway-model`, `x-gateway-cache`, `x-gateway-route` and `x-gateway-fallback` headers. |

## Quick start

```bash
ollama pull llama3.2:3b && ollama pull qwen2.5:7b && ollama pull nomic-embed-text
pip install -e ".[dev]"
cp config.example.yaml config.yaml
llm-gateway serve --config config.yaml          # http://127.0.0.1:8080/dashboard
```

```bash
curl -s http://127.0.0.1:8080/v1/chat/completions \
  -H "Authorization: Bearer team-search-key" \
  -d '{"model": "auto", "messages": [{"role": "user", "content": "What is the capital of Japan?"}]}' -i
# x-gateway-model: small
# x-gateway-route: auto: complexity 0.016 < 0.5
# x-gateway-cache: miss      (send it again: exact)
```

Or with the OpenAI SDK:

```python
from openai import OpenAI
client = OpenAI(base_url="http://127.0.0.1:8080/v1", api_key="team-search-key")
client.chat.completions.create(model="auto", messages=[{"role": "user", "content": "Explain the CAP theorem."}])
```

## Measuring it

A gateway is only worth running if it saves money or time **without making answers worse**, so the load test checks correctness, not just speed. [`loadtest/workload.yaml`](loadtest/workload.yaml) has 38 requests:

- **16 first-time questions**, 8 easy and 8 hard (our own labels, used to score the router);
- **4 exact repeats** and **10 paraphrases** that a cache *should* answer;
- **8 near misses** that look like an earlier question but need a different answer ("capital of Japan" → "capital of South Korea", "5 km in meters" → "5 miles in meters"). A cache must *not* reuse those answers, and the test counts every time it does.

Each answer is checked for the expected fact (for example "Tokyo", "pivot", "1010"). One script runs every configuration against local models and writes the tables below:

```bash
bash scripts/run_experiments.sh
```

### Results

<!-- results:start -->
Models `llama3.2:3b` (small) and `qwen2.5:7b` (large) on Ollama, temperature 0, 1 request(s) at a time, cache similarity 0.92, routing threshold 0.5. Cost is notional (0.10 vs 0.60 per 1k tokens, set in the config) to show relative savings.

| | all-large | routing | routing+cache |
|---|---|---|---|
| Correct answers | 100% | 100% | 100% |
| Correct: easy / hard | 100% / 100% | 100% / 100% | 100% / 100% |
| Latency p50 / p95 | 4.21 s / 28.95 s | 3.49 s / 29.34 s | 0.40 s / 27.91 s |
| Wall time, whole workload | 429.3 s | 363.5 s | 239.9 s |
| Large-model calls | 38/38 | 12/38 | 9/38 |
| Tokens used by models (prompt + answer) | 13,339 | 13,048 | 8,056 |
| Notional cost | 8.003 | 5.681 | 3.978 |
| Cache hits on repeats + paraphrases | 0% | 0% | 86% |
| Wrong cache hits (near misses served from cache) | 0/8 | 0/8 | 0/8 |
| Router decision: hard → large, easy → small | –, – | 100%, 100% | 100%, 100% |
| Hard prompts actually served by large | 100% | 100% | 100% |
| Fallbacks / circuit-open skips | 0 / 0 | 0 / 0 | 0 / 0 |
| Errors | 0 | 0 | 0 |

**Rate limit:** 40 rapid requests on a key allowed 30 per minute: 30 served, 10 refused with 429.
<!-- results:end -->

**What this shows**

- **Routing alone** moved 26 of 38 requests to the small model: notional cost fell 29% (8.00 → 5.68) with every answer still passing its check. The router sent all 8 hard prompts to the large model and all easy ones to the small model.
- **Routing + cache** halved cost (−50%, 8.00 → 3.98) and cut total time 44% (429 s → 240 s). Median latency fell from 4.2 s to 0.4 s because 12 of the 14 repeats and paraphrases were answered from the cache, and none of the 8 look-alike questions got a cached answer.
- **p95 latency barely moved (≈28 s)**: the slowest requests are long answers from the large model, which neither routing nor caching shortens.
- **Read with care.** The workload is deliberately repetitive (14 of 38 requests are repeats or paraphrases), so cache savings depend on how repetitive real traffic is. The keyword checks catch wrong facts, not the quality gap between a 3B and a 7B answer, and the cost per token is notional.

### What happened under load

The first full run sent 4 requests at a time to one laptop. Long answers from `qwen2.5:7b` then took over 60 seconds, past the gateway's timeout. The gateway kept serving: requests fell back to the small model, and after 3 failures the circuit breaker skipped the large model for 30 seconds. But that distorted the comparison. In the "all on the large model" baseline, 5 of 38 requests were answered by the small model and 2 failed when both models timed out (p95 latency 111 s). The router had scored every hard prompt for the large model, but only 43% were served by it.

That run is kept in [`loadtest/results/overload-c4/`](loadtest/results/overload-c4/). Since then the report counts fallbacks and circuit-open skips, and separates the router's *decision* from the model that *answered*, so overload can't pass for savings. The comparison above runs one request at a time with a 300 s timeout.

### Choosing the cache threshold

<!-- sweep:start -->
Paraphrases and look-alikes matched to their original prompt at each similarity threshold, with `nomic-embed-text`. The gateway's threshold (0.92) was fixed before this ran.

| Threshold | Paraphrases matched | Look-alikes wrongly matched |
|---|---|---|
| 0.80 | 10/10 | 5/8 |
| 0.85 | 9/10 | 3/8 |
| 0.88 | 9/10 | 1/8 |
| 0.90 | 8/10 | 1/8 |
| 0.92 | 8/10 | 0/8 |
| 0.94 | 7/10 | 0/8 |
| 0.96 | 5/10 | 0/8 |
<!-- sweep:end -->

### Known limits

- **The router is a heuristic, and its test is not independent.** I wrote both the routing rules and the workload's easy/hard labels, so scoring well on this workload says less than scoring well on prompts it was not designed around.
- **Correctness is a keyword check.** It catches wrong facts and refusals, not subtle quality differences between the small and large model.
- **Budgets are checked before a request and charged after it,** so one request can take a key slightly over its budget; the next one is refused.
- **State is in memory.** Cache, limits and metrics reset on restart and are per process; a multi-replica deployment would need Redis or similar.
- **No streaming yet** (`stream: true` returns 400).

## Development

```bash
pytest -q                      # tests use fake models and embeddings: no Ollama needed
ruff check gateway tests && mypy gateway
```

```
gateway/
├── app.py        # FastAPI: /v1/chat/completions, /v1/models, /metrics, /stats, /dashboard
├── router.py     # complexity score, model choice, circuit breaker
├── cache.py      # exact + embedding cache with namespaces, TTL and LRU eviction
├── limits.py     # token-bucket rate limits and daily token budgets per key
├── metrics.py    # Prometheus metrics and the dashboard summary
├── providers.py  # OpenAI-compatible model calls and Ollama embeddings
├── loadtest.py   # workload replay, report and cache-threshold sweep
└── dashboard.html
```

## Contact

**Enoch Das Nemili**, MS Computer Science, George Washington University · [GitHub](https://github.com/Enoch-Nemili) · [Portfolio](https://enoch-nemili.github.io/)
