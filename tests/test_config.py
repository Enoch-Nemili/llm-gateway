"""Config loading and validation."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from gateway.config import GatewayConfig, load_config

from .conftest import make_config


def test_example_config_loads():
    cfg = load_config("config.example.yaml")
    assert cfg.model("large").upstream == "qwen2.5:7b"
    assert cfg.model("nope") is None


def test_config_rejects_bad_setups():
    base = make_config().model_dump()
    dup = {**base, "models": base["models"] + [base["models"][0]]}
    with pytest.raises(ValidationError, match="unique"):
        GatewayConfig.model_validate(dup)
    with pytest.raises(ValidationError, match="not in models"):
        GatewayConfig.model_validate({**base, "routing": {"small": "tiny"}})
    with pytest.raises(ValidationError, match="keys must be unique"):
        GatewayConfig.model_validate({**base, "keys": base["keys"] + [base["keys"][0]]})
