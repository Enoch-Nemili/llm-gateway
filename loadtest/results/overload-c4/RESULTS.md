| | all-large | routing | routing+cache |
|---|---|---|---|
| Correct answers | 100% | 100% | 100% |
| Correct: easy / hard | 100% / 100% | 100% / 100% | 100% / 100% |
| Latency p50 / p95 | 20.22 s / 111.52 s | 6.50 s / 111.00 s | 5.36 s / 110.17 s |
| Wall time, whole workload | 392.4 s | 307.9 s | 203.3 s |
| Large-model calls | 31/38 | 5/38 | 4/38 |
| Tokens used by models (prompt + answer) | 11,301 | 11,649 | 7,640 |
| Notional cost | 5.083 | 2.955 | 2.191 |
| Cache hits on repeats + paraphrases | 0% | 0% | 86% |
| Wrong cache hits (near misses served from cache) | 0/8 | 0/8 | 0/8 |
| Router: hard → large, easy → small | 43%, 0% | 43%, 100% | 38%, 100% |
| Errors | 2 | 1 | 0 |
