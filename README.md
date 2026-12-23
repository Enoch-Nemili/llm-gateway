# LLM Gateway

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
*Not run yet: these numbers come only from `scripts/run_experiments.sh` on real models.*
<!-- results:end -->

### What happened under load

The first full run sent 4 requests at a time to one laptop. Long answers from `qwen2.5:7b` then took over 60 seconds, past the gateway's timeout. The gateway kept serving: requests fell back to the small model, and after 3 failures the circuit breaker skipped the large model for 30 seconds. But that distorted the comparison. In the "all on the large model" baseline, 5 of 38 requests were answered by the small model and 2 failed when both models timed out (p95 latency 111 s). The router had scored every hard prompt for the large model, but only 43% were served by it.

That run is kept in [`loadtest/results/overload-c4/`](loadtest/results/overload-c4/). Since then the report counts fallbacks and circuit-open skips, and separates the router's *decision* from the model that *answered*, so overload can't pass for savings. The comparison above runs one request at a time with a 300 s timeout.

### Choosing the cache threshold

<!-- sweep:start -->
*Not run yet.*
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
