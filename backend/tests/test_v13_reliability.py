from __future__ import annotations

import json
import time
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from backend.app.core.security import SessionCredentialVault, redact_secrets
from backend.app.providers.adapters import (
    GeminiAdapter,
    OllamaAdapter,
    OpenAICompatibleAdapter,
)
from backend.app.providers.base import (
    ProviderRequest,
    is_reasoning_model,
    resolve_effective_max_tokens,
)


def _mock_resp(status: int, body: dict, text: str = ""):
    r = MagicMock()
    r.status_code = status
    r.json.return_value = body
    r.text = text or json.dumps(body)
    return r


def test_reasoning_model_detection_and_token_headroom():
    assert is_reasoning_model("gemini", "gemini-3.5-flash-lite") is True
    assert is_reasoning_model("ollama", "qwen3:8b") is True
    assert is_reasoning_model("ollama", "deepseek-r1:8b") is True
    assert is_reasoning_model("openai", "o3-mini") is True
    assert is_reasoning_model("openai", "gpt-4o-mini") is False

    # Small requested budget automatically receives >=256 headroom on reasoning models
    assert resolve_effective_max_tokens("gemini", "gemini-3.5-flash-lite", 48) == 256
    assert resolve_effective_max_tokens("ollama", "qwen3:8b", 48) == 256
    # Non-reasoning keeps exact small budget
    assert resolve_effective_max_tokens("openai", "gpt-4o-mini", 48) == 48
    # Respects hard cap
    assert resolve_effective_max_tokens("gemini", "gemini-3.5-flash-lite", 99999) == 4096


@pytest.mark.asyncio
async def test_gemini_adaptive_retry_on_max_tokens_truncation():
    adapter = GeminiAdapter()
    mock_client = AsyncMock()
    mock_client.__aenter__.return_value = mock_client

    # First response: truncated empty text due to MAX_TOKENS reasoning exhaustion
    truncated = _mock_resp(
        200,
        {
            "candidates": [{"content": {"parts": [{"text": "thinking...", "thought": True}]}, "finishReason": "MAX_TOKENS"}],
            "usageMetadata": {"promptTokenCount": 20, "candidatesTokenCount": 0, "thoughtsTokenCount": 256},
        },
    )
    # Second response (after adaptive budget bump): clean complete answer
    recovered = _mock_resp(
        200,
        {
            "candidates": [{"content": {"parts": [{"text": "billing"}]}, "finishReason": "STOP"}],
            "usageMetadata": {"promptTokenCount": 20, "candidatesTokenCount": 2, "thoughtsTokenCount": 140},
        },
    )
    mock_client.post.side_effect = [truncated, recovered]

    with patch("backend.app.providers.adapters.httpx.AsyncClient", return_value=mock_client):
        res = await adapter.generate(
            ProviderRequest(provider="gemini", model="gemini-3.5-flash-lite", prompt="Classify", max_tokens=48, api_key="AIzaDummyKey123456789012")
        )
    assert res.status == "completed"
    assert res.output == "billing"
    assert res.failure_category is None
    assert res.reasoning_tokens == 140
    assert res.retry_count == 1
    assert res.token_budget_used == 512  # doubled from 256


@pytest.mark.asyncio
async def test_gemini_timeout_and_empty_no_retry_on_wrong_answer():
    adapter = GeminiAdapter()
    mock_client = AsyncMock()
    mock_client.__aenter__.return_value = mock_client
    mock_client.post.side_effect = httpx.ReadTimeout("timed out")

    with patch("backend.app.providers.adapters.httpx.AsyncClient", return_value=mock_client):
        timeout_res = await adapter.generate(
            ProviderRequest(provider="gemini", model="gemini-3.5-flash-lite", prompt="x", api_key="AIzaDummyKey123456789012")
        )
    assert timeout_res.status == "error"
    assert timeout_res.failure_category == "timeout"

    # Never retry a valid non-empty response even if answer is "wrong"
    mock_client.post.side_effect = None
    mock_client.post.return_value = _mock_resp(
        200,
        {"candidates": [{"content": {"parts": [{"text": "sales"}]}, "finishReason": "STOP"}]},
    )
    mock_client.post.reset_mock()
    with patch("backend.app.providers.adapters.httpx.AsyncClient", return_value=mock_client):
        ok = await adapter.generate(
            ProviderRequest(provider="gemini", model="gemini-3.5-flash-lite", prompt="x", api_key="AIzaDummyKey123456789012")
        )
    assert ok.output == "sales"
    assert ok.retry_count == 0
    assert mock_client.post.call_count == 1


@pytest.mark.asyncio
async def test_openai_compatible_truncation_and_timeout_and_no_redirect():
    adapter = OpenAICompatibleAdapter("groq", "Groq", "https://api.groq.com/openai/v1")
    mock_client = AsyncMock()
    mock_client.__aenter__.return_value = mock_client
    mock_client.post.return_value = _mock_resp(
        200,
        {
            "choices": [{"message": {"content": ""}, "finish_reason": "length"}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 48, "completion_tokens_details": {"reasoning_tokens": 48}},
        },
    )

    with patch("backend.app.providers.adapters.httpx.AsyncClient", return_value=mock_client) as cls_mock:
        res = await adapter.generate(
            ProviderRequest(provider="groq", model="qwen3-32b", prompt="hi", max_tokens=48, api_key="gsk_dummykey1234567890")
        )
        # Ensure follow_redirects=False SSRF protection is enforced
        assert cls_mock.call_args.kwargs.get("follow_redirects") is False
    assert res.failure_category == "truncated"
    assert res.reasoning_tokens == 48


@pytest.mark.asyncio
async def test_ollama_disable_thinking_and_think_tag_stripping():
    adapter = OllamaAdapter()
    mock_client = AsyncMock()
    mock_client.__aenter__.return_value = mock_client
    mock_client.post.return_value = _mock_resp(
        200,
        {"response": "<think>internal thought</think>billing", "done_reason": "stop", "prompt_eval_count": 30, "eval_count": 10},
    )
    from backend.app.core.config import get_settings

    s = get_settings()
    orig = s.allow_local_ollama
    try:
        s.allow_local_ollama = True
        with patch("backend.app.providers.adapters.httpx.AsyncClient", return_value=mock_client):
            res = await adapter.generate(
                ProviderRequest(provider="ollama", model="qwen3:8b", prompt="Classify", max_tokens=48, disable_thinking=True)
            )
        sent_json = mock_client.post.call_args.kwargs["json"]
        assert sent_json["think"] is False
        assert sent_json["options"]["num_predict"] == 256
        assert res.output == "billing"
        assert res.reasoning_tokens >= 1
    finally:
        s.allow_local_ollama = orig


def test_secret_header_redaction_and_credential_expiry():
    msg = "Failed with x-goog-api-key: AIzaTestKey987654321 and x-api-key=sk_test_1234567890"
    red = redact_secrets(msg)
    assert "AIzaTestKey" not in red
    assert "sk_test_123456" not in red
    assert "[REDACTED]" in red

    vault = SessionCredentialVault(default_ttl_seconds=0.05)
    vault.set_key("s-exp", "gemini", "AIzaFakeKey123456")
    assert vault.get_key("s-exp", "gemini") == "AIzaFakeKey123456"
    time.sleep(0.08)
    assert vault.get_key("s-exp", "gemini") is None


def test_benchmark_120_dataset_integrity():
    ds_path = Path(__file__).resolve().parents[2] / "datasets" / "benchmark_120.json"
    ds = json.loads(ds_path.read_text(encoding="utf-8"))
    assert ds["total_cases"] == 120
    assert ds["split_counts"] == {"dev": 60, "val": 30, "test": 30}
    cats = {}
    for c in ds["cases"]:
        cats[c["category"]] = cats.get(c["category"], 0) + 1
    assert len(cats) == 6
    assert all(v == 20 for v in cats.values())
