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
