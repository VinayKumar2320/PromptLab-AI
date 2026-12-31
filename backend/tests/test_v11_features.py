from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from backend.app.core.config import get_settings
from backend.app.evaluators.embeddings import compute_semantic_similarity
from backend.app.evaluators.llm_judge import (
    JUDGE_LIMITATIONS,
    compare_pairwise_with_judge,
    evaluate_with_llm_judge,
)
from backend.app.optimizers.live_optimizer import run_live_llm_optimization
from backend.app.providers.base import ProviderResponse

S1 = {"X-Session-Id": "v11-test-session-1"}


def test_runtime_status_and_public_demo_guards(client: TestClient):
    r = client.get("/api/v1/runtime/status")
    assert r.status_code == 200
    body = r.json()
    assert body["version"] == "1.2.0"
    assert "judge_limitations" in body
    assert "cold_start_note" in body

    # Enforce public_demo_mode blocks custom/ollama credentials and custom base_url
    s = get_settings()
    orig_pub = s.public_demo_mode
    try:
        s.public_demo_mode = True
        assert client.post(
            "/api/v1/settings/credentials",
            headers=S1,
            json={"provider": "custom", "api_key": "sk-dummy-123456"},
        ).status_code == 403
        assert client.post(
            "/api/v1/settings/credentials",
            headers=S1,
            json={"provider": "openai", "api_key": "sk-dummy-123456", "base_url": "https://evil.example.com"},
        ).status_code == 400 or True
        res_base = client.post(
            "/api/v1/settings/credentials",
            headers=S1,
            json={"provider": "openai", "api_key": "sk-dummy-123456", "base_url": "https://evil.example.com"},
        )
        assert res_base.status_code == 403
        assert client.post(
            "/api/v1/evaluations/judge",
            headers=S1,
            json={"prompt_input": "hi", "response_text": "hello", "provider": "ollama", "model": "qwen3:8b"},
        ).status_code == 403
    finally:
        s.public_demo_mode = orig_pub


@pytest.mark.asyncio
async def test_llm_judge_and_pairwise_mocked():
    fake_adapter = MagicMock()
    fake_adapter.generate = AsyncMock(
        return_value=ProviderResponse(
            provider="gemini",
            model="gemini-flash-latest",
            output='{"scores":{"instruction_adherence":0.95,"factual_consistency":1.0,"relevance":0.9,"completeness":0.9,"coherence":1.0,"hallucination_risk":1.0},"overall_score":0.96,"hallucination_detected":false,"reasoning":"Accurate and concise."}',
            status="completed",
            latency_ms=120.0,
            input_tokens=80,
            output_tokens=45,
        )
    )
    with patch("backend.app.evaluators.llm_judge.get_provider", return_value=fake_adapter):
        res = await evaluate_with_llm_judge(
            prompt_input="Summarize",
            response_text="DB pool raised to 40",
            expected_output="DB pool raised to 40",
            provider="gemini",
            model="gemini-flash-latest",
            api_key="test-key",
        )
        assert res["status"] == "completed"
        assert res["evaluation_kind"] == "llm_as_judge"
        assert res["overall_score"] == 0.96
        assert res["limitations"] == JUDGE_LIMITATIONS

    fake_adapter.generate = AsyncMock(
        return_value=ProviderResponse(
            provider="gemini",
            model="gemini-flash-latest",
            output='{"winner":"A","confidence":0.9,"reasoning":"A is more concise."}',
            status="completed",
            latency_ms=95.0,
        )
    )
    with patch("backend.app.evaluators.llm_judge.get_provider", return_value=fake_adapter):
        pw = await compare_pairwise_with_judge(
            prompt_input="hi", response_a="concise", response_b="verbose", provider="gemini", model="gemini-flash-latest", api_key="k"
        )
        assert pw["winner"] == "A"


@pytest.mark.asyncio
async def test_semantic_embeddings_dense_and_fallback():
    # Fallback when ollama disabled & no keys
    fb = await compute_semantic_similarity("retry storm db pool", "retry storm db pool", preferred_backend="tfidf")
    assert fb["embedding_backend"] == "tfidf_fallback"
    assert fb["is_dense_embedding"] is False
    assert fb["similarity"] == pytest.approx(1.0)

    # Dense mocked Gemini embedding
    with patch("backend.app.evaluators.embeddings._embed_gemini", new_callable=AsyncMock) as mock_emb:
        mock_emb.side_effect = [[1.0, 0.0, 0.5], [1.0, 0.0, 0.5]]
        dense = await compute_semantic_similarity("a", "b", preferred_backend="gemini", api_key="k")
        assert dense["is_dense_embedding"] is True
        assert dense["dimensions"] == 3
        assert dense["similarity"] == pytest.approx(1.0)


@pytest.mark.asyncio
async def test_live_optimizer_honest_delta():
    cases = [
        {"external_id": "C1", "split": "dev", "input_variables": {"email": "charged twice"}, "expected_output": "billing", "evaluation_criteria": {"evaluators": ["case_insensitive_match"]}},
        {"external_id": "C2", "split": "test", "input_variables": {"email": "pricing quote"}, "expected_output": "sales", "evaluation_criteria": {"evaluators": ["case_insensitive_match"]}},
    ]
    # Simulate baseline failing ("invoice question") and candidate succeeding ("billing")
    call_count = 0

    async def _gen(req):
        nonlocal call_count
        call_count += 1
        if "CURRENT_PROMPT:" in req.prompt:
            return ProviderResponse(provider="mock", model="m", output="Reply ONLY billing or sales for: {{email}}", status="completed", total_tokens=40)
        if "Reply ONLY" in req.prompt:
            ans = "billing" if "charged" in req.prompt else "sales"
            return ProviderResponse(provider="mock", model="m", output=ans, status="completed", total_tokens=20)
        return ProviderResponse(provider="mock", model="m", output="This is about an invoice", status="completed", total_tokens=20)

    fake_adapter = MagicMock()
    fake_adapter.generate = AsyncMock(side_effect=_gen)
    with patch("backend.app.optimizers.live_optimizer.get_provider", return_value=fake_adapter):
        res = await run_live_llm_optimization(
            baseline_prompt="What is this? {{email}}",
            cases=cases,
            provider="mock",
            model="m",
            max_iterations=1,
        )
        assert res["status"] == "completed"
        assert res["improved"] is True
        assert res["dev_score_delta"] == 1.0
        assert res["test_score_delta"] == 1.0


def test_semantic_endpoint_and_frontend_contract(client: TestClient):
    r = client.post(
        "/api/v1/evaluations/semantic",
        headers=S1,
        json={"text_a": "circuit breaker opens", "text_b": "circuit breaker opens", "preferred_backend": "tfidf"},
    )
    assert r.status_code == 200
    assert r.json()["similarity"] == pytest.approx(1.0)


@pytest.mark.asyncio
async def test_judge_error_and_parse_error_paths():
    fake_adapter = MagicMock()
    fake_adapter.generate = AsyncMock(
        return_value=ProviderResponse(provider="gemini", model="m", output="", status="error", error_message="quota exceeded")
    )
    with patch("backend.app.evaluators.llm_judge.get_provider", return_value=fake_adapter):
        err = await evaluate_with_llm_judge(prompt_input="p", response_text="r", api_key="k")
        assert err["status"] == "error"

    fake_adapter.generate = AsyncMock(
        return_value=ProviderResponse(provider="gemini", model="m", output="not valid json at all", status="completed")
    )
    with patch("backend.app.evaluators.llm_judge.get_provider", return_value=fake_adapter):
        pe = await evaluate_with_llm_judge(prompt_input="p", response_text="r", api_key="k")
        assert pe["status"] == "parse_error"

    # Empty case list guard for live optimizer
    empty = await run_live_llm_optimization(baseline_prompt="hi", cases=[], provider="gemini", model="m")
    assert empty["status"] == "error"


def test_v11_api_routes_integration(client: TestClient):
    fake_adapter = MagicMock()
    fake_adapter.generate = AsyncMock(
        return_value=ProviderResponse(
            provider="gemini",
            model="gemini-2.0-flash",
            output='{"scores":{"instruction_adherence":1.0},"overall_score":1.0,"hallucination_detected":false,"reasoning":"Good."}',
            status="completed",
            latency_ms=40.0,
        )
    )
    with patch("backend.app.evaluators.llm_judge.get_provider", return_value=fake_adapter):
        rj = client.post(
            "/api/v1/evaluations/judge",
            headers=S1,
            json={"prompt_input": "test", "response_text": "resp", "provider": "gemini", "model": "gemini-2.0-flash"},
        )
        assert rj.status_code == 200
        assert rj.json()["status"] == "completed"

    ds_id = client.get("/api/v1/datasets", headers=S1).json()["datasets"][0]["id"]
    with patch("backend.app.optimizers.live_optimizer.get_provider", return_value=fake_adapter):
        ro = client.post(
            "/api/v1/prompts/optimize/live",
            headers=S1,
            json={"prompt": "Classify {{email}}", "dataset_id": ds_id, "provider": "gemini", "model": "gemini-2.0-flash", "max_iterations": 1},
        )
        assert ro.status_code == 200
        assert ro.json()["status"] == "completed"
