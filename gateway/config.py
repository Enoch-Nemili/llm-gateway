"""Gateway configuration, loaded from YAML and validated with Pydantic."""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, Field, model_validator


class ModelConfig(BaseModel):
    """One model behind the gateway."""

    name: str  # the name clients use, e.g. "small"
    upstream: str  # the provider's model id, e.g. "llama3.2:3b"
    base_url: str = "http://localhost:11434/v1"
    tier: str = "small"  # "small" or "large"
    cost_per_1k_tokens: float = 0.0  # notional cost, for budgets and reports
    timeout_s: float = 60.0


class KeyConfig(BaseModel):
    """An API key: who it belongs to and what it may spend."""

    key: str
    team: str
    requests_per_minute: int = 60
    daily_token_budget: int = 200_000


class RoutingConfig(BaseModel):
    enabled: bool = True
    small: str = "small"
    large: str = "large"
    # Prompts scoring at or above this go to the large model (see router.complexity).
    threshold: float = 0.5
    fallback: bool = True
    # After this many consecutive failures a model is skipped for `cooldown_s`.
    breaker_failures: int = 3
    breaker_cooldown_s: float = 30.0


class CacheConfig(BaseModel):
    enabled: bool = True
    embed_model: str = "nomic-embed-text"
    embed_url: str = "http://localhost:11434"
    similarity: float = 0.92
    ttl_s: float = 3600.0
    max_entries: int = 5000


class GatewayConfig(BaseModel):
    models: list[ModelConfig]
    keys: list[KeyConfig] = Field(default_factory=list)
    routing: RoutingConfig = Field(default_factory=RoutingConfig)
    cache: CacheConfig = Field(default_factory=CacheConfig)

    @model_validator(mode="after")
    def _check(self) -> GatewayConfig:
        names = [m.name for m in self.models]
        if len(names) != len(set(names)):
            raise ValueError("model names must be unique")
        if self.routing.enabled:
            for role in (self.routing.small, self.routing.large):
                if role not in names:
                    raise ValueError(f"routing model {role!r} is not in models")
        keys = [k.key for k in self.keys]
        if len(keys) != len(set(keys)):
            raise ValueError("API keys must be unique")
        return self

    def model(self, name: str) -> ModelConfig | None:
        return next((m for m in self.models if m.name == name), None)


def load_config(path: str | Path) -> GatewayConfig:
    return GatewayConfig.model_validate(yaml.safe_load(Path(path).read_text(encoding="utf-8")))
