from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.api.deps import get_or_create_session
from backend.app.core.database import get_db
from backend.app.core.security import credential_vault
from backend.app.models.entities import UserSession
from backend.app.observability.service import TraceBuilder
from backend.app.providers.adapters import PROVIDER_REGISTRY, get_provider
from backend.app.providers.base import ProviderRequest

router = APIRouter(prefix="/api/v1/playground", tags=["playground"])


class ModelTarget(BaseModel):
    provider: str
    model: str
    base_url: str | None = None


class PlaygroundExecuteRequest(BaseModel):
    provider: str = "demo"
    model: str = "recorded-balanced-demo"
    prompt: str = Field(..., min_length=1, max_length=40000)
    system_prompt: str = Field(default="", max_length=20000)
    temperature: float = Field(default=0.2, ge=0.0, le=2.0)
    top_p: float = Field(default=0.95, ge=0.0, le=1.0)
    max_tokens: int = Field(default=512, ge=16, le=8192)
    timeout_seconds: float = Field(default=30.0, ge=2.0, le=120.0)
    seed: int | None = None
    json_schema: dict[str, Any] | None = None
    base_url: str | None = None


class PlaygroundCompareRequest(BaseModel):
    targets: list[ModelTarget] = Field(..., min_length=1, max_length=6)
    prompt: str = Field(..., min_length=1, max_length=40000)
    system_prompt: str = Field(default="", max_length=20000)
    temperature: float = Field(default=0.2, ge=0.0, le=2.0)
    top_p: float = Field(default=0.95, ge=0.0, le=1.0)
    max_tokens: int = Field(default=512, ge=16, le=8192)
    timeout_seconds: float = Field(default=30.0, ge=2.0, le=120.0)
    seed: int | None = None
    json_schema: dict[str, Any] | None = None


def _resp_to_dict(resp: Any) -> dict[str, Any]:
    return {
        "provider": resp.provider,
        "model": resp.model,
        "output": resp.output,
        "status": resp.status,
        "input_tokens": resp.input_tokens,
        "output_tokens": resp.output_tokens,
        "total_tokens": resp.total_tokens,
        "ttft_ms": resp.ttft_ms,
        "latency_ms": resp.latency_ms,
        "estimated_cost_usd": resp.estimated_cost_usd,
        "retry_count": resp.retry_count,
        "error_message": resp.error_message,
        "metric_provenance": resp.metric_provenance,
    }


@router.post("/execute")
async def execute_single(
    payload: PlaygroundExecuteRequest,
    sess: UserSession = Depends(get_or_create_session),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    pid = payload.provider.lower()
    if pid not in PROVIDER_REGISTRY:
        raise HTTPException(status_code=404, detail=f"Unsupported provider '{pid}'.")
    trace = TraceBuilder("/api/v1/playground/execute", "POST", sess.id)
    adapter = get_provider(pid)
    api_key = credential_vault.get_key(sess.id, pid)
    base_url = payload.base_url or credential_vault.get_base_url(sess.id, pid)

    resp = await adapter.generate(
        ProviderRequest(
            provider=pid,
            model=payload.model,
            prompt=payload.prompt,
            system_prompt=payload.system_prompt,
            temperature=payload.temperature,
            top_p=payload.top_p,
            max_tokens=min(payload.max_tokens, sess.max_tokens),
            timeout_seconds=min(payload.timeout_seconds, sess.request_timeout_seconds),
            seed=payload.seed,
            json_schema=payload.json_schema,
            api_key=api_key,
            base_url=base_url,
        )
    )
    sess.budget_spent_usd += resp.estimated_cost_usd
    trace.add_span("provider_inference", resp.latency_ms, status="ok" if resp.status == "completed" else "error")
    trace.persist(
        db,
        provider=pid,
        model_id=payload.model,
        status_code=200 if resp.status == "completed" else 502,
        ttft_ms=resp.ttft_ms,
        input_tokens=resp.input_tokens,
        output_tokens=resp.output_tokens,
        cost_usd=resp.estimated_cost_usd,
        retry_count=resp.retry_count,
        error_category="provider_error" if resp.status == "error" else None,
        allow_content_logging=sess.log_content,
    )
    out = _resp_to_dict(resp)
    out["trace_id"] = trace.trace_id
    return out


@router.post("/compare")
async def compare_models(
    payload: PlaygroundCompareRequest,
    sess: UserSession = Depends(get_or_create_session),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    sem = asyncio.Semaphore(max(1, min(sess.max_concurrency, 4)))
    trace = TraceBuilder("/api/v1/playground/compare", "POST", sess.id)

    async def _run_target(target: ModelTarget) -> dict[str, Any]:
        async with sem:
            pid = target.provider.lower()
            if pid not in PROVIDER_REGISTRY:
                return {
                    "provider": pid, "model": target.model, "status": "error",
                    "output": "", "error_message": f"Unsupported provider '{pid}'.",
                }
            adapter = get_provider(pid)
            resp = await adapter.generate(
                ProviderRequest(
                    provider=pid,
                    model=target.model,
                    prompt=payload.prompt,
                    system_prompt=payload.system_prompt,
                    temperature=payload.temperature,
                    top_p=payload.top_p,
                    max_tokens=min(payload.max_tokens, sess.max_tokens),
                    timeout_seconds=min(payload.timeout_seconds, sess.request_timeout_seconds),
                    seed=payload.seed,
                    json_schema=payload.json_schema,
                    api_key=credential_vault.get_key(sess.id, pid),
                    base_url=target.base_url or credential_vault.get_base_url(sess.id, pid),
                )
            )
            return _resp_to_dict(resp)

    results = await asyncio.gather(*(_run_target(t) for t in payload.targets))
    total_cost = sum(float(r.get("estimated_cost_usd", 0.0)) for r in results)
    total_in = sum(int(r.get("input_tokens", 0)) for r in results)
    total_out = sum(int(r.get("output_tokens", 0)) for r in results)
    sess.budget_spent_usd += total_cost
    trace.add_span("parallel_compare", max((r.get("latency_ms", 0.0) for r in results), default=0.0), attributes={"targets": len(results)})
    trace.persist(
        db,
        provider="multi",
        model_id=",".join(t.model for t in payload.targets)[:120],
        input_tokens=total_in,
        output_tokens=total_out,
        cost_usd=total_cost,
        allow_content_logging=sess.log_content,
    )
    return {"results": results, "trace_id": trace.trace_id, "total_cost_usd": round(total_cost, 6)}


@router.post("/execute/stream")
async def stream_execute(
    payload: PlaygroundExecuteRequest,
    sess: UserSession = Depends(get_or_create_session),
) -> StreamingResponse:
    pid = payload.provider.lower()
    if pid not in PROVIDER_REGISTRY:
        raise HTTPException(status_code=404, detail=f"Unsupported provider '{pid}'.")
    adapter = get_provider(pid)
    req = ProviderRequest(
        provider=pid,
        model=payload.model,
        prompt=payload.prompt,
        system_prompt=payload.system_prompt,
        temperature=payload.temperature,
        top_p=payload.top_p,
        max_tokens=min(payload.max_tokens, sess.max_tokens),
        timeout_seconds=min(payload.timeout_seconds, sess.request_timeout_seconds),
        seed=payload.seed,
        json_schema=payload.json_schema,
        api_key=credential_vault.get_key(sess.id, pid),
        base_url=payload.base_url or credential_vault.get_base_url(sess.id, pid),
    )

    async def event_gen() -> AsyncIterator[str]:
        async for chunk in adapter.stream(req):
            yield f"data: {json.dumps({'chunk': chunk})}\n\n"
            await asyncio.sleep(0.02)
        yield "data: [DONE]\n\n"

    return StreamingResponse(event_gen(), media_type="text/event-stream")
