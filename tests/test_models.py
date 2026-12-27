"""Unit tests for Groq provider (mocked), concurrency, error handling, and model registry."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
import pytest
from groq import APITimeoutError, AuthenticationError, NotFoundError, RateLimitError

from database.db import DatabaseManager
from models.base import ModelConfig, ModelResponse
from models.groq_provider import DemoModelProvider, GroqProvider, run_models_concurrently
from models.model_registry import ModelRegistry


def _make_model(key="m1", name="Test Model", model_id="openai/gpt-oss-120b") -> ModelConfig:
    return ModelConfig(
        key=key,
        name=name,
        model_id=model_id,
        input_price_per_1m=0.33,
        output_price_per_1m=0.71,
    )


def _mock_completion(content="print('ok')", prompt_tokens=100, completion_tokens=50, total_tokens=150):
    usage = (
        SimpleNamespace(
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
        )
        if prompt_tokens is not None
        else None
    )
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content), finish_reason="stop")],
        usage=usage,
    )


def test_groq_provider_success_with_usage():
    fake_client = MagicMock()
    fake_client.chat.completions.create.return_value = _mock_completion("Answer", 1000, 2000, 3000)

    provider = GroqProvider(
        api_key="gsk_test_fake_key_123456",
        client_factory=lambda **_: fake_client,
    )
    resp = provider.generate("Write hello world", _make_model())
    assert resp.is_success is True
    assert resp.provider == "groq"
    assert resp.is_demo is False
    assert resp.content == "Answer"
    assert resp.input_tokens == 1000
    assert resp.output_tokens == 2000
    assert resp.total_tokens == 3000
    assert resp.estimated_cost == pytest.approx(0.00175, rel=1e-6)
    assert resp.latency_seconds is not None and resp.latency_seconds >= 0


def test_groq_provider_missing_usage_metadata_never_fabricated():
    fake_client = MagicMock()
    fake_client.chat.completions.create.return_value = _mock_completion(
        content="No usage", prompt_tokens=None, completion_tokens=None, total_tokens=None
    )
    provider = GroqProvider(
        api_key="gsk_test_fake_key_123456",
        client_factory=lambda **_: fake_client,
    )
    resp = provider.generate("Test prompt", _make_model())
    assert resp.is_success is True
    assert resp.input_tokens is None
    assert resp.output_tokens is None
    assert resp.total_tokens is None
    assert resp.estimated_cost is None


def test_groq_provider_missing_api_key():
    provider = GroqProvider(api_key="")
    resp = provider.generate("Hello", _make_model())
    assert resp.is_success is False
    assert resp.status == "error"
    assert "GROQ_API_KEY" in resp.error_message


def test_groq_provider_handles_auth_not_found_and_retries():
    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    resp_401 = httpx.Response(401, request=req)
    resp_404 = httpx.Response(404, request=req)
    resp_429 = httpx.Response(429, request=req)

    # Auth error
    c_auth = MagicMock()
    c_auth.chat.completions.create.side_effect = AuthenticationError("Invalid key", response=resp_401, body=None)
    p_auth = GroqProvider(api_key="gsk_invalid_secret_key", client_factory=lambda **_: c_auth)
    r_auth = p_auth.generate("Hi", _make_model())
    assert r_auth.status == "error"
    assert "Authentication failed" in r_auth.error_message
    assert "gsk_invalid_secret_key" not in r_auth.error_message

    # Unavailable model
    c_404 = MagicMock()
    c_404.chat.completions.create.side_effect = NotFoundError("Model missing", response=resp_404, body=None)
    p_404 = GroqProvider(api_key="gsk_valid_fake_key", client_factory=lambda **_: c_404)
    r_404 = p_404.generate("Hi", _make_model(model_id="deprecated/model"))
    assert r_404.status == "error"
    assert "unavailable" in r_404.error_message.lower()

    # Rate limit retry succeeds on second attempt
    c_retry = MagicMock()
    c_retry.chat.completions.create.side_effect = [
        RateLimitError("Too many requests", response=resp_429, body=None),
        _mock_completion("Recovered"),
    ]
    p_retry = GroqProvider(api_key="gsk_valid_fake_key", max_retries=1, client_factory=lambda **_: c_retry)
    r_retry = p_retry.generate("Hi", _make_model())
    assert r_retry.is_success is True
    assert r_retry.content == "Recovered"

    # Timeout exhausted
    c_timeout = MagicMock()
    c_timeout.chat.completions.create.side_effect = APITimeoutError(request=req)
    p_timeout = GroqProvider(api_key="gsk_valid_fake_key", max_retries=0, client_factory=lambda **_: c_timeout)
    r_timeout = p_timeout.generate("Hi", _make_model())
    assert r_timeout.status == "error"
    assert "timed out" in r_timeout.error_message.lower()


def test_concurrent_execution_isolates_failures():
    models = [
        _make_model("a", "Model A", "model-a"),
        _make_model("b", "Model B", "model-b"),
        _make_model("c", "Model C", "model-c"),
    ]

    class PartialFailProvider:
        provider_name = "groq"

        def generate(self, prompt, model_config, system_prompt=None):
            if model_config.model_id == "model-b":
                raise RuntimeError("Simulated crash in B")
            return ModelResponse(
                provider="groq",
                model_id=model_config.model_id,
                model_name=model_config.name,
                content=f"ok:{model_config.model_id}",
                latency_seconds=0.1,
                status="success",
            )

    results = run_models_concurrently(PartialFailProvider(), "Solve X", models)
    assert len(results) == 3
    assert results[0].is_success is True and results[0].model_id == "model-a"
    assert results[1].is_success is False and results[1].model_id == "model-b"
    assert results[2].is_success is True and results[2].model_id == "model-c"


def test_demo_provider_clearly_labelled():
    demo = DemoModelProvider()
    resp = demo.generate("Write quicksort", _make_model())
    assert resp.is_demo is True
    assert resp.provider == "demo"
    assert "DEMO MODE" in resp.content
    assert resp.input_tokens is None
    assert resp.estimated_cost is None


def test_model_registry_persistence_and_availability(tmp_path: Path):
    db = DatabaseManager(tmp_path / "reg.db")
    reg = ModelRegistry(db=db)
    models = reg.list_models()
    assert len(models) == 3

    reg.update_model(
        "qwen_3_8_27b",
        model_id="qwen/custom-model",
        enabled=False,
        input_price_per_1m=0.5,
        output_price_per_1m=1.5,
    )
    reloaded = ModelRegistry(db=db)
    qwen = reloaded.get_model_by_key("qwen_3_8_27b")
    assert qwen.model_id == "qwen/custom-model"
    assert qwen.enabled is False
    assert qwen.input_price_per_1m == 0.5

    avail = reloaded.check_availability(["openai/gpt-oss-120b", "openai/gpt-oss-20b"])
    assert avail["openai/gpt-oss-120b"] is True
    assert avail["qwen/custom-model"] is False

    reloaded.reset_to_defaults()
    assert reloaded.get_model_by_key("qwen_3_8_27b").enabled is True
