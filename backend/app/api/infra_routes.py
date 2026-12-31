from __future__ import annotations

import time
import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from backend.app.api.deps import get_or_create_session
from backend.app.core.database import get_db
from backend.app.core.security import credential_vault
from backend.app.models.entities import (
    Dataset,
    EvaluationRecord,
    Experiment,
    PromptAnalysisRecord,
    ReliabilityReport,
    RequestTrace,
    RoutingDecision,
    UserSession,
)
from backend.app.observability.service import TraceBuilder
from backend.app.providers.adapters import PROVIDER_REGISTRY, get_provider
from backend.app.providers.base import ProviderRequest
from backend.app.reliability.engine import run_reliability_suite
from backend.app.routing.router import ROUTING_STRATEGIES, model_router

router = APIRouter(tags=["infrastructure"])


class RouteRequest(BaseModel):
    prompt: str = Field(..., min_length=1, max_length=40000)
    system_prompt: str = ""
    strategy: str = "balanced"
    require_json_schema: bool = False
    prefer_local: bool = False
    privacy_strict: bool = False
    max_latency_ms: float | None = None
    allow_semantic_cache: bool = False
    custom_weights: dict[str, float] | None = None
    available_providers: list[str] | None = None


class ReliabilityRunRequest(BaseModel):
    name: str = "Reliability Suite Run"
    prompt: str = Field(..., min_length=1, max_length=40000)
    system_prompt: str = ""
    sample_output: str | None = None


class ChatMessage(BaseModel):
    role: str
    content: str


class OpenAIChatRequest(BaseModel):
    model: str = "auto"
    messages: list[ChatMessage] = Field(..., min_length=1)
    temperature: float = 0.2
    max_tokens: int = 512
    strategy: str = "balanced"


@router.post("/api/v1/router/simulate")
def simulate_routing(
    payload: RouteRequest,
    sess: UserSession = Depends(get_or_create_session),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if payload.strategy not in ROUTING_STRATEGIES:
        raise HTTPException(status_code=400, detail=f"Strategy must be one of {ROUTING_STRATEGIES}.")
    remaining = max(0.0, sess.budget_limit_usd - sess.budget_spent_usd)
    decision = model_router.select_model(
        payload.prompt,
        strategy=payload.strategy,
        require_json_schema=payload.require_json_schema,
        prefer_local=payload.prefer_local,
        privacy_strict=payload.privacy_strict,
        max_latency_ms=payload.max_latency_ms,
        remaining_budget_usd=remaining,
        available_providers=payload.available_providers,
        custom_weights=payload.custom_weights,
    )
    row = RoutingDecision(
        session_id=sess.id,
        strategy=payload.strategy,
        selected_provider=decision["selected_provider"],
        selected_model=decision["selected_model"],
        task_complexity=decision["task_complexity"],
        cache_hit=False,
        cache_type="simulation",
        fallback_triggered=decision["fallback_triggered"],
        estimated_cost_usd=decision["estimated_cost_usd"],
        estimated_savings_usd=decision["estimated_savings_usd"],
        rationale=decision["rationale"],
        rejected_alternatives=decision["rejected_alternatives"],
    )
    db.add(row)
    db.commit()
    decision["decision_id"] = row.id
    decision["mode"] = "simulation"
    decision["circuit_breakers"] = model_router.breaker_status()
    return decision


@router.post("/api/v1/router/execute")
async def execute_routed(
    payload: RouteRequest,
    sess: UserSession = Depends(get_or_create_session),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    trace = TraceBuilder("/api/v1/router/execute", "POST", sess.id)
    remaining = max(0.0, sess.budget_limit_usd - sess.budget_spent_usd)

    # Choose providers that actually have keys or demo/ollama
    configured_provs = [c["provider"] for c in credential_vault.list_configured_providers(sess.id)]
    usable = payload.available_providers or (["demo"] + configured_provs)

    t_route = time.perf_counter()
    decision = model_router.select_model(
        payload.prompt,
        strategy=payload.strategy,
        require_json_schema=payload.require_json_schema,
        prefer_local=payload.prefer_local,
        privacy_strict=payload.privacy_strict,
        max_latency_ms=payload.max_latency_ms,
        remaining_budget_usd=remaining,
        available_providers=usable,
        custom_weights=payload.custom_weights,
    )
    trace.add_span("model_routing", (time.perf_counter() - t_route) * 1000, attributes={"selected": decision["selected_model"]})

    sel_prov = decision["selected_provider"]
    sel_model = decision["selected_model"]
    allow_sem = payload.allow_semantic_cache or sess.enable_semantic_cache

    cached, cache_type = model_router.cache.lookup(
        sess.id, sel_model, payload.prompt, payload.system_prompt, allow_semantic=allow_sem
    )
    trace.add_span("cache_lookup", 0.3, attributes={"cache_type": cache_type})

    if cached:
        db.add(
            RoutingDecision(
                session_id=sess.id,
                strategy=payload.strategy,
                selected_provider=sel_prov,
                selected_model=sel_model,
                task_complexity=decision["task_complexity"],
                cache_hit=True,
                cache_type=cache_type,
                fallback_triggered=False,
                estimated_cost_usd=0.0,
                estimated_savings_usd=cached.cost_usd,
                rationale=f"Served from {cache_type} session cache.",
                rejected_alternatives=decision["rejected_alternatives"],
            )
        )
        db.commit()
        trace.persist(db, provider=sel_prov, model_id=sel_model, cache_hit=True, routing_summary=decision["rationale"])
        return {
            "decision": decision,
            "cache_hit": True,
            "cache_type": cache_type,
            "output": cached.output,
            "cost_usd": 0.0,
            "trace_id": trace.trace_id,
        }

    adapter = get_provider(sel_prov if sel_prov in PROVIDER_REGISTRY else "demo")
    resp = await adapter.generate(
        ProviderRequest(
            provider=adapter.provider_id,
            model=sel_model,
            prompt=payload.prompt,
            system_prompt=payload.system_prompt,
            api_key=credential_vault.get_key(sess.id, adapter.provider_id),
            timeout_seconds=sess.request_timeout_seconds,
            max_tokens=min(512, sess.max_tokens),
        )
    )
    breaker = model_router.get_breaker(adapter.provider_id)
    fallback_used = decision["fallback_triggered"]

    if resp.status == "error":
        breaker.record_failure()
        # Automatic fallback to demo profile so gateway stays resilient
        fallback_used = True
        fb = get_provider("demo")
        resp = await fb.generate(
            ProviderRequest(provider="demo", model="recorded-balanced-demo", prompt=payload.prompt, system_prompt=payload.system_prompt)
        )
    else:
        breaker.record_success()
        model_router.cache.store(
            sess.id, sel_model, adapter.provider_id, payload.prompt, resp.output, resp.estimated_cost_usd,
            payload.system_prompt, allow_semantic=allow_sem,
        )

    sess.budget_spent_usd += resp.estimated_cost_usd
    trace.add_span("provider_inference", resp.latency_ms, attributes={"fallback": fallback_used})
    db.add(
        RoutingDecision(
            session_id=sess.id,
            strategy=payload.strategy,
            selected_provider=resp.provider,
            selected_model=resp.model,
            task_complexity=decision["task_complexity"],
            cache_hit=False,
            cache_type=cache_type,
            fallback_triggered=fallback_used,
            estimated_cost_usd=resp.estimated_cost_usd,
            estimated_savings_usd=decision["estimated_savings_usd"],
            rationale=decision["rationale"],
            rejected_alternatives=decision["rejected_alternatives"],
        )
    )
    db.commit()
    trace.persist(
        db,
        provider=resp.provider,
        model_id=resp.model,
        input_tokens=resp.input_tokens,
        output_tokens=resp.output_tokens,
        cost_usd=resp.estimated_cost_usd,
        retry_count=resp.retry_count,
        routing_summary=decision["rationale"],
    )
    return {
        "decision": decision,
        "cache_hit": False,
        "cache_type": cache_type,
        "fallback_triggered": fallback_used,
        "output": resp.output,
        "latency_ms": resp.latency_ms,
        "cost_usd": resp.estimated_cost_usd,
        "metric_provenance": resp.metric_provenance,
        "trace_id": trace.trace_id,
    }


@router.get("/api/v1/router/history")
def routing_history(
    sess: UserSession = Depends(get_or_create_session),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    rows = (
        db.query(RoutingDecision)
        .filter(RoutingDecision.session_id == sess.id)
        .order_by(RoutingDecision.created_at.desc())
        .limit(40)
        .all()
    )
    return {
        "decisions": [
            {
                "id": r.id,
                "strategy": r.strategy,
                "selected_provider": r.selected_provider,
                "selected_model": r.selected_model,
                "task_complexity": r.task_complexity,
                "cache_hit": r.cache_hit,
                "cache_type": r.cache_type,
                "fallback_triggered": r.fallback_triggered,
                "estimated_cost_usd": r.estimated_cost_usd,
                "estimated_savings_usd": r.estimated_savings_usd,
                "rationale": r.rationale,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ],
        "cache_stats": model_router.cache.stats(sess.id),
        "circuit_breakers": model_router.breaker_status(),
    }


@router.post("/v1/chat/completions")
async def openai_compatible_chat_completions(
    payload: OpenAIChatRequest,
    sess: UserSession = Depends(get_or_create_session),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """OpenAI-compatible gateway endpoint backed by PromptLab Intelligent Router."""
    sys_msg = "\n".join(m.content for m in payload.messages if m.role == "system")
    user_msg = "\n".join(m.content for m in payload.messages if m.role != "system")

    if payload.model == "auto":
        decision = model_router.select_model(user_msg, strategy=payload.strategy, available_providers=["demo"])
        prov, model_id = decision["selected_provider"], decision["selected_model"]
    else:
        prov, model_id = ("demo", payload.model) if "demo" in payload.model else ("openai", payload.model)

    adapter = get_provider(prov)
    resp = await adapter.generate(
        ProviderRequest(
            provider=prov,
            model=model_id,
            prompt=user_msg,
            system_prompt=sys_msg,
            temperature=payload.temperature,
            max_tokens=payload.max_tokens,
            api_key=credential_vault.get_key(sess.id, prov),
        )
    )
    if resp.status == "error":
        raise HTTPException(status_code=502, detail=resp.error_message or "Upstream provider error.")
    return {
        "id": f"chatcmpl-{uuid.uuid4().hex[:16]}",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": f"{resp.provider}/{resp.model}",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": resp.output},
                "finish_reason": "stop",
            }
        ],
        "usage": {
            "prompt_tokens": resp.input_tokens,
            "completion_tokens": resp.output_tokens,
            "total_tokens": resp.total_tokens,
        },
        "x_promptlab_provenance": resp.metric_provenance,
    }


@router.post("/api/v1/reliability/run")
def run_reliability(
    payload: ReliabilityRunRequest,
    sess: UserSession = Depends(get_or_create_session),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    trace = TraceBuilder("/api/v1/reliability/run", "POST", sess.id)
    report = run_reliability_suite(
        payload.prompt,
        system_prompt=payload.system_prompt,
        sample_output=payload.sample_output,
    )
    row = ReliabilityReport(
        session_id=sess.id,
        name=payload.name,
        execution_mode=report["execution_mode"],
        total_tests=report["total_tests"],
        passed_tests=report["passed_tests"],
        failed_tests=report["failed_tests"],
        security_score=report["security_score"],
        results_json=report["results"],
        summary_json=report["summary"],
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    trace.add_span("reliability_suite", 3.2, attributes={"tests": report["total_tests"], "failed": report["failed_tests"]})
    trace.persist(db, provider="internal", model_id="agentguard-sandbox", evaluation_score=report["security_score"] / 100.0)
    report["id"] = row.id
    report["name"] = row.name
    report["trace_id"] = trace.trace_id
    return report


@router.get("/api/v1/reliability/reports")
def list_reliability_reports(
    sess: UserSession = Depends(get_or_create_session),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    rows = (
        db.query(ReliabilityReport)
        .filter(ReliabilityReport.session_id == sess.id)
        .order_by(ReliabilityReport.created_at.desc())
        .limit(30)
        .all()
    )
    return {
        "reports": [
            {
                "id": r.id,
                "name": r.name,
                "execution_mode": r.execution_mode,
                "total_tests": r.total_tests,
                "passed_tests": r.passed_tests,
                "failed_tests": r.failed_tests,
                "security_score": r.security_score,
                "summary": r.summary_json,
                "results": r.results_json,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]
    }


@router.get("/api/v1/observability/traces")
def list_traces(
    limit: int = Query(default=50, ge=1, le=200),
    sess: UserSession = Depends(get_or_create_session),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    rows = (
        db.query(RequestTrace)
        .filter(RequestTrace.session_id == sess.id)
        .order_by(RequestTrace.created_at.desc())
        .limit(limit)
        .all()
    )
    return {
        "traces": [
            {
                "id": t.id,
                "trace_id": t.trace_id,
                "endpoint": t.endpoint,
                "method": t.method,
                "provider": t.provider,
                "model_id": t.model_id,
                "status_code": t.status_code,
                "duration_ms": t.duration_ms,
                "ttft_ms": t.ttft_ms,
                "input_tokens": t.input_tokens,
                "output_tokens": t.output_tokens,
                "cost_usd": t.cost_usd,
                "cache_hit": t.cache_hit,
                "retry_count": t.retry_count,
                "error_category": t.error_category,
                "routing_summary": t.routing_summary,
                "evaluation_score": t.evaluation_score,
                "content_logged": t.content_logged,
                "spans": t.spans_json,
                "created_at": t.created_at.isoformat(),
            }
            for t in rows
        ]
    }


@router.get("/api/v1/analytics/summary")
def analytics_summary(
    sess: UserSession = Depends(get_or_create_session),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    prompts_analyzed = db.query(PromptAnalysisRecord).filter(PromptAnalysisRecord.session_id == sess.id).count()
    eval_runs = db.query(EvaluationRecord).filter(EvaluationRecord.session_id == sess.id).count()
    dataset_count = db.query(Dataset).filter(or_(Dataset.session_id == sess.id, Dataset.is_builtin.is_(True))).count()
    exps = (
        db.query(Experiment)
        .filter(or_(Experiment.session_id == sess.id, Experiment.is_builtin.is_(True)))
        .order_by(Experiment.created_at.desc())
        .all()
    )
    traces = db.query(RequestTrace).filter(RequestTrace.session_id == sess.id).all()

    total_trace_tokens = sum(t.input_tokens + t.output_tokens for t in traces)
    total_exp_tokens = sum(e.total_tokens for e in exps)
    total_cost = sum(t.cost_usd for t in traces) + sum(e.total_cost_usd for e in exps)
    cache_hits = sum(1 for t in traces if t.cache_hit)
    error_traces = sum(1 for t in traces if t.status_code >= 400 or t.error_category)
    avg_eval = (
        db.query(func.avg(EvaluationRecord.overall_score))
        .filter(EvaluationRecord.session_id == sess.id)
        .scalar()
    )
    latest_exp_score = (exps[0].summary_json or {}).get("overall", {}).get("mean") if exps else None

    model_usage: dict[str, int] = {}
    for t in traces:
        model_usage[t.model_id] = model_usage.get(t.model_id, 0) + 1

    return {
        "prompts_analyzed": prompts_analyzed,
        "evaluation_runs": eval_runs,
        "experiments_count": len(exps),
        "datasets_count": dataset_count,
        "available_models": 11,
        "avg_evaluation_score": round(float(avg_eval), 4) if avg_eval is not None else latest_exp_score,
        "token_consumption": total_trace_tokens + total_exp_tokens,
        "estimated_cost_usd": round(total_cost, 6),
        "request_volume": len(traces),
        "error_rate": round(error_traces / len(traces), 4) if traces else 0.0,
        "cache_hit_rate": round(cache_hits / len(traces), 4) if traces else 0.0,
        "model_usage": [{"model": k, "count": v} for k, v in model_usage.items()],
        "recent_experiments": [
            {
                "id": e.id,
                "name": e.name,
                "status": e.status,
                "execution_mode": e.execution_mode,
                "is_builtin": e.is_builtin,
                "overall_score": (e.summary_json or {}).get("overall", {}).get("mean", 0.0),
                "pass_rate": (e.summary_json or {}).get("overall", {}).get("pass_rate", 0.0),
                "created_at": e.created_at.isoformat(),
            }
            for e in exps[:5]
        ],
        "execution_mode": sess.execution_mode,
        "privacy": {"content_logging_enabled": sess.log_content},
    }
