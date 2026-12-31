from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.app.providers.adapters import (
    AnthropicAdapter,
    GeminiAdapter,
    HuggingFaceAdapter,
    OllamaAdapter,
    OpenAICompatibleAdapter,
)
from backend.app.providers.base import ProviderRequest


def _mock_response(status_code: int, json_body: dict | list, text: str = ""):
    resp = MagicMock()
    resp.status_code = status_code
    resp.json.return_value = json_body
    resp.text = text or str(json_body)
    return resp


@pytest.mark.asyncio
async def test_openai_compatible_adapter_success_and_error_redaction():
    adapter = OpenAICompatibleAdapter("openai", "OpenAI", "https://api.openai.com/v1")
    req_no_key = ProviderRequest(provider="openai", model="gpt-4o-mini", prompt="hi")
    err = await adapter.generate(req_no_key)
    assert err.status == "error"

    ok_resp = _mock_response(
        200,
        {
            "choices": [{"message": {"content": "hello"}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        },
    )
    mock_client = AsyncMock()
    mock_client.__aenter__.return_value = mock_client
    mock_client.post.return_value = ok_resp
    mock_client.get.return_value = _mock_response(200, {"data": [{"id": "gpt-4o-mini", "context_length": 128000}]})

    with patch("backend.app.providers.adapters.httpx.AsyncClient", return_value=mock_client):
        res = await adapter.generate(ProviderRequest(provider="openai", model="gpt-4o-mini", prompt="hi", api_key="sk-secretkey1234567890"))
        assert res.status == "completed"
        assert res.output == "hello"
        assert res.metric_provenance["tokens"] == "measured"

        models = await adapter.list_models(api_key="sk-secretkey1234567890")
        assert models[0].discovery_source == "live_api_discovery"

    # Error redaction check
    mock_client.post.return_value = _mock_response(401, {}, "Invalid key sk-1234567890abcdef12345")
    with patch("backend.app.providers.adapters.httpx.AsyncClient", return_value=mock_client):
        res_err = await adapter.generate(ProviderRequest(provider="openai", model="gpt-4o-mini", prompt="hi", api_key="sk-1234567890abcdef12345"))
        assert res_err.status == "error"
        assert "sk-123456" not in (res_err.error_message or "")
        assert "[REDACTED]" in (res_err.error_message or "")


@pytest.mark.asyncio
async def test_anthropic_gemini_hf_adapters():
    mock_client = AsyncMock()
    mock_client.__aenter__.return_value = mock_client

    # Anthropic
    mock_client.post.return_value = _mock_response(
        200,
        {"content": [{"type": "text", "text": "claude reply"}], "usage": {"input_tokens": 12, "output_tokens": 6}},
    )
    mock_client.get.return_value = _mock_response(200, {"data": [{"id": "claude-3-5-sonnet", "display_name": "Claude"}]})
    ant = AnthropicAdapter()
    with patch("backend.app.providers.adapters.httpx.AsyncClient", return_value=mock_client):
        r = await ant.generate(ProviderRequest(provider="anthropic", model="claude", prompt="hi", system_prompt="sys", api_key="sk-ant-1234567890123456"))
        assert r.status == "completed" and r.output == "claude reply"
        ms = await ant.list_models(api_key="sk-ant-1234567890123456")
        assert ms[0].discovery_source == "live_api_discovery"

    # Gemini
    mock_client.post.return_value = _mock_response(
        200,
        {
            "candidates": [{"content": {"parts": [{"text": "gemini reply"}]}}],
            "usageMetadata": {"promptTokenCount": 8, "candidatesTokenCount": 4},
        },
    )
    mock_client.get.return_value = _mock_response(
        200,
        {"models": [{"name": "models/gemini-2.0-flash", "displayName": "Gemini Flash", "supportedGenerationMethods": ["generateContent"]}]},
    )
    gem = GeminiAdapter()
    with patch("backend.app.providers.adapters.httpx.AsyncClient", return_value=mock_client):
        r = await gem.generate(ProviderRequest(provider="gemini", model="gemini-2.0-flash", prompt="hi", api_key="AIzaSyDummyKeyForTestingOnly123"))
        assert r.status == "completed" and r.output == "gemini reply"
        ms = await gem.list_models(api_key="AIzaSyDummyKeyForTestingOnly123")
        assert ms[0].id == "gemini-2.0-flash"

    # HuggingFace
    mock_client.post.return_value = _mock_response(200, [{"generated_text": "hf reply"}])
    hf = HuggingFaceAdapter()
    with patch("backend.app.providers.adapters.httpx.AsyncClient", return_value=mock_client):
        r = await hf.generate(ProviderRequest(provider="huggingface", model="llama", prompt="hi", api_key="hf_12345678901234567890"))
        assert r.status == "completed" and r.output == "hf reply"


@pytest.mark.asyncio
async def test_ollama_adapter_disabled_in_test_mode():
    ol = OllamaAdapter()
    res = await ol.generate(ProviderRequest(provider="ollama", model="llama3.2:3b", prompt="hi"))
    assert res.status == "error"
    assert "disabled" in (res.error_message or "").lower()
    models = await ol.list_models()
    assert len(models) >= 1
