"""PromptLab AI v1.1.0 API routes: LLM-as-judge, dense embeddings,
live LLM prompt optimization, and public runtime capability discovery."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session

from backend.app.api.deps import get_or_create_session
from backend.app.core.config import get_settings
from backend.app.core.database import get_db
from backend.app.core.security import credential_vault
from backend.app.evaluators.embeddings import compute_semantic_similarity
from backend.app.evaluators.llm_judge import (
    DEFAULT_RUBRIC,
    JUDGE_LIMITATIONS,
    compare_pairwise_with_judge,
    evaluate_with_llm_judge,
)
from backend.app.models.entities import Dataset, TestCase, UserSession
from backend.app.observability.service import TraceBuilder
from backend.app.optimizers.live_optimizer import run_live_llm_optimization
from backend.app.providers.adapters import PROVIDER_REGISTRY

router = APIRouter(prefix="/api/v1", tags=["v1.1-live-ai"])


class JudgeRequest(BaseModel):
    prompt_input: str = Field(..., max_length=20000)
    response_text: str = Field(..., min_length=1, max_length=20000)
    expected_output: str = ""
    reference_context: str = ""
    rubric: dict[str, str] | None = None
    provider: str = "gemini"
    model: str = "gemini-2.0-flash"


class PairwiseJudgeRequest(BaseModel):
    prompt_input: str = Field(..., max_length=20000)
    response_a: str = Field(..., min_length=1, max_length=20000)
    response_b: str = Field(..., min_length=1, max_length=20000)
    reference_context: str = ""
    provider: str = "gemini"
    model: str = "gemini-2.0-flash"


class SemanticRequest(BaseModel):
    text_a: str = Field(..., min_length=1, max_length=20000)
    text_b: str = Field(..., min_length=1, max_length=20000)
    preferred_backend: str = Field(default="auto")  # auto | ollama | gemini | openai | tfidf
    model: str | None = None


class LiveOptimizeRequest(BaseModel):
    prompt: str = Field(..., min_length=1, max_length=20000)
    dataset_id: str | None = None
    cases: list[dict[str, Any]] = Field(default_factory=list)
    provider: str = "gemini"
    model: str = "gemini-2.0-flash"
    max_iterations: int = Field(default=2, ge=1, le=3)
    max_concurrency: int = Field(default=2, ge=1, le=4)
    max_cost_usd: float = Field(default=0.50, ge=0.01, le=10.0)


def _resolve_provider_key(settings, sess: UserSession, provider: str) -> str | None:
    """Resolve session BYOK key; only allow env key in non-public local deployments."""
    key = credential_vault.get_key(sess.id, provider)
    if key:
        return key
    if settings.public_demo_mode:
        return None
    env_map = {
        "openai": settings.openai_api_key,
        "anthropic": settings.anthropic_api_key,
        "gemini": settings.gemini_api_key,
        "groq": settings.groq_api_key,
        "xai": settings.xai_api_key,
        "openrouter": settings.openrouter_api_key,
        "mistral": settings.mistral_api_key,
        "huggingface": settings.huggingface_api_key,
    }
    val = env_map.get(provider, "")
    return val if val else None


def _guard_public_provider(settings, provider: str) -> None:
    pid = provider.lower()
    if pid not in PROVIDER_REGISTRY:
        raise HTTPException(status_code=404, detail=f"Unsupported provider '{pid}'.")
    if settings.public_demo_mode and pid in {"custom", "ollama"}:
        raise HTTPException(
            status_code=403,
            detail=f"Provider '{pid}' is disabled on the public backend for security.",
        )


@router.get("/runtime/status")
def runtime_status() -> dict[str, Any]:
    s = get_settings()
    return {
        "status": "ok",
        "version": s.app_version,
        "public_demo_mode": s.public_demo_mode,
        "ollama_enabled": s.allow_local_ollama and not s.public_demo_mode,
        "custom_endpoints_enabled": not s.public_demo_mode,
        "content_logging_enabled": s.log_content,
        "supported_modes": [
            "instant_demo",
            "byok_live",
            "free_tier",
            *(["local_ollama"] if (s.allow_local_ollama and not s.public_demo_mode) else []),
        ],
        "default_judge_rubric": DEFAULT_RUBRIC,
        "judge_limitations": JUDGE_LIMITATIONS,
        "cold_start_note": (
            "Free-tier backends may sleep after inactivity (~30-60s cold start). "
            "Frontend automatically falls back to standalone browser mode while unavailable."
        ),
    }


@router.post("/evaluations/judge")
async def llm_judge_endpoint(
    payload: JudgeRequest,
    sess: UserSession = Depends(get_or_create_session),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    s = get_settings()
    pid = payload.provider.lower()
    _guard_public_provider(s, pid)
    api_key = _resolve_provider_key(s, sess, pid)
    base_url = credential_vault.get_base_url(sess.id, pid) if not s.public_demo_mode else None

    trace = TraceBuilder("/api/v1/evaluations/judge", "POST", sess.id)
    res = await evaluate_with_llm_judge(
        prompt_input=payload.prompt_input,
        response_text=payload.response_text,
        expected_output=payload.expected_output,
        reference_context=payload.reference_context,
        rubric=payload.rubric,
        provider=pid,
        model=payload.model,
        api_key=api_key,
        base_url=base_url,
    )
    trace.add_span("llm_judge", float(res.get("latency_ms", 0.0)), status="ok" if res["status"] == "completed" else "error")
    trace.persist(
        db,
        provider=pid,
        model_id=payload.model,
        status_code=200 if res["status"] == "completed" else 502,
        input_tokens=int(res.get("input_tokens", 0)),
        output_tokens=int(res.get("output_tokens", 0)),
        cost_usd=float(res.get("estimated_cost_usd", 0.0)),
        evaluation_score=res.get("overall_score"),
    )
    res["trace_id"] = trace.trace_id
    return res


@router.post("/evaluations/judge/pairwise")
async def llm_pairwise_endpoint(
    payload: PairwiseJudgeRequest,
    sess: UserSession = Depends(get_or_create_session),
) -> dict[str, Any]:
    s = get_settings()
    pid = payload.provider.lower()
    _guard_public_provider(s, pid)
    return await compare_pairwise_with_judge(
        prompt_input=payload.prompt_input,
        response_a=payload.response_a,
        response_b=payload.response_b,
        reference_context=payload.reference_context,
        provider=pid,
        model=payload.model,
        api_key=_resolve_provider_key(s, sess, pid),
        base_url=credential_vault.get_base_url(sess.id, pid) if not s.public_demo_mode else None,
    )


@router.post("/evaluations/semantic")
async def semantic_similarity_endpoint(
    payload: SemanticRequest,
    sess: UserSession = Depends(get_or_create_session),
) -> dict[str, Any]:
    s = get_settings()
    pref = payload.preferred_backend.lower()
    key = None
    if pref == "gemini":
        key = _resolve_provider_key(s, sess, "gemini")
    elif pref == "openai":
        key = _resolve_provider_key(s, sess, "openai")
    elif pref == "auto":
        key = _resolve_provider_key(s, sess, "gemini") or _resolve_provider_key(s, sess, "openai")
    return await compute_semantic_similarity(
        payload.text_a,
        payload.text_b,
        preferred_backend=pref,
        api_key=key,
        model=payload.model,
    )


@router.post("/prompts/optimize/live")
async def live_optimize_endpoint(
    payload: LiveOptimizeRequest,
    sess: UserSession = Depends(get_or_create_session),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    s = get_settings()
    pid = payload.provider.lower()
    _guard_public_provider(s, pid)
    api_key = _resolve_provider_key(s, sess, pid)

    cases_data = list(payload.cases)
    if payload.dataset_id:
        ds = db.query(Dataset).filter(
            Dataset.id == payload.dataset_id,
            or_(Dataset.session_id == sess.id, Dataset.is_builtin.is_(True)),
        ).first()
        if not ds:
            raise HTTPException(status_code=404, detail="Dataset not found.")
        tcs = db.query(TestCase).filter(TestCase.dataset_id == ds.id).all()
        cases_data = [
            {
                "external_id": tc.external_id,
                "split": tc.split,
                "input_variables": tc.input_variables,
                "expected_output": tc.expected_output,
                "reference_context": tc.reference_context,
                "evaluation_criteria": tc.evaluation_criteria,
            }
            for tc in tcs
        ]

    if not cases_data:
        raise HTTPException(status_code=400, detail="Provide dataset_id or inline cases for live optimization.")

    trace = TraceBuilder("/api/v1/prompts/optimize/live", "POST", sess.id)
    res = await run_live_llm_optimization(
        baseline_prompt=payload.prompt,
        cases=cases_data,
        provider=pid,
        model=payload.model,
        api_key=api_key,
        base_url=credential_vault.get_base_url(sess.id, pid) if not s.public_demo_mode else None,
        max_iterations=payload.max_iterations,
        max_concurrency=payload.max_concurrency,
        max_cost_usd=min(payload.max_cost_usd, max(0.01, sess.budget_limit_usd - sess.budget_spent_usd)),
    )
    sess.budget_spent_usd += float(res.get("total_cost_usd", 0.0))
    db.commit()
    trace.add_span("live_llm_optimization", 10.0, attributes={"provider": pid, "model": payload.model})
    trace.persist(
        db,
        provider=pid,
        model_id=payload.model,
        input_tokens=int(res.get("total_tokens", 0)),
        cost_usd=float(res.get("total_cost_usd", 0.0)),
        evaluation_score=res.get("winner_dev_score"),
    )
    res["trace_id"] = trace.trace_id
    return res
