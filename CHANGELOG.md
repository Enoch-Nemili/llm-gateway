# Changelog

All notable changes to this project. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project follows
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.1.0] - 2026-12-26

First release: one OpenAI-compatible endpoint in front of many models.

### Added
- Config and model providers for Ollama (#2).
- `model: "auto"` routing by prompt complexity, with fallback to the other tier and a circuit breaker after 3 failures (#4).
- Semantic cache: exact match or cosine similarity ≥ 0.92, namespaced per model, system prompt and history, only for deterministic requests (#6).
- Per-key token-bucket rate limits and daily token budgets, returning 429 with `Retry-After` (#8).
- OpenAI-compatible API, Prometheus `/metrics`, `/stats` and a live `/dashboard`; every response says what happened in `x-gateway-*` headers (#10).
- Load test, report and cache-threshold sweep (#12).
- Results on local models: routing + cache cut notional cost 50% and total time 44%, with every answer still correct and 0/8 wrong cache hits (#16).
- Project website (#18, #20).

### Changed
- Reports count fallbacks and circuit-open skips, and keep the router's decision apart from the model that answered, so overload can't pass for savings (#14).

[Unreleased]: https://github.com/Enoch-Nemili/llm-gateway/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/Enoch-Nemili/llm-gateway/releases/tag/v0.1.0
