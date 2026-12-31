from __future__ import annotations

import difflib
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session

from backend.app.analyzers.prompt_doctor import analyze_prompt
from backend.app.api.deps import get_or_create_session
from backend.app.core.database import get_db
from backend.app.core.security import extract_template_variables, render_safe_template
from backend.app.models.entities import (
    Dataset,
    PromptAnalysisRecord,
    PromptArtifact,
    PromptVersion,
    TestCase,
    UserSession,
)
from backend.app.observability.service import TraceBuilder
from backend.app.optimizers.engine import OPTIMIZATION_MODES, STRATEGIES, optimize_prompt
from backend.app.repositories.seed import SYSTEM_SESSION

router = APIRouter(prefix="/api/v1/prompts", tags=["prompts"])


class AnalyzePromptRequest(BaseModel):
    prompt: str = Field(..., max_length=40000)
    task_type: str = Field(default="general", max_length=64)


class OptimizePromptRequest(BaseModel):
    prompt: str = Field(..., min_length=1, max_length=40000)
    task_type: str = Field(default="general", max_length=64)
    mode: str = Field(default="balanced")
    algorithm: str = Field(default="beam")  # greedy | beam | evolutionary
    max_iterations: int = Field(default=3, ge=1, le=6)
    beam_width: int = Field(default=3, ge=1, le=5)
    strategies: list[str] | None = None
    dataset_id: str | None = None


class CreatePromptRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    task_type: str = Field(default="general", max_length=64)
    description: str = Field(default="", max_length=2000)
    tags: list[str] = Field(default_factory=list)
    content: str = Field(..., min_length=1, max_length=40000)
    system_prompt: str = Field(default="", max_length=20000)
    change_note: str = Field(default="Initial version", max_length=500)


class CreateVersionRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=40000)
    system_prompt: str = Field(default="", max_length=20000)
    change_note: str = Field(default="", max_length=500)
    tags: list[str] = Field(default_factory=list)
    is_production: bool = False


class RenderTemplateRequest(BaseModel):
    template: str = Field(..., max_length=40000)
    variables: dict[str, Any] = Field(default_factory=dict)


@router.post("/analyze")
def analyze_prompt_endpoint(
    payload: AnalyzePromptRequest,
    sess: UserSession = Depends(get_or_create_session),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    trace = TraceBuilder("/api/v1/prompts/analyze", "POST", sess.id)
    result = analyze_prompt(payload.prompt, task_type=payload.task_type)
    trace.add_span("deterministic_analysis", 1.5, attributes={"issues": len(result["issues"]), "task_type": payload.task_type})

    rec = PromptAnalysisRecord(
        session_id=sess.id,
        task_type=payload.task_type,
        overall_score=result["overall_score"],
        issue_count=len(result["issues"]),
        analysis_mode="deterministic",
        summary_json={"scores": result["scores"], "security_risk_level": result["security_risk_level"]},
    )
    db.add(rec)
    db.commit()
    trace.persist(
        db,
        provider="internal",
        model_id="prompt-doctor-deterministic",
        input_tokens=result["token_estimate"],
        evaluation_score=result["overall_score"] / 100.0,
        raw_payload={"task_type": payload.task_type, "prompt_chars": len(payload.prompt)},
        allow_content_logging=sess.log_content,
    )
    result["analysis_id"] = rec.id
    result["trace_id"] = trace.trace_id
    return result


@router.get("/optimizer/options")
def optimizer_options() -> dict[str, Any]:
    return {
        "strategies": STRATEGIES,
        "modes": list(OPTIMIZATION_MODES.keys()),
        "algorithms": ["greedy", "beam", "evolutionary"],
    }


@router.post("/optimize")
def optimize_prompt_endpoint(
    payload: OptimizePromptRequest,
    sess: UserSession = Depends(get_or_create_session),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if payload.mode not in OPTIMIZATION_MODES:
        raise HTTPException(status_code=400, detail=f"Unknown optimization mode '{payload.mode}'.")
    if payload.algorithm not in {"greedy", "beam", "evolutionary"}:
        raise HTTPException(status_code=400, detail="Algorithm must be greedy, beam, or evolutionary.")

    trace = TraceBuilder("/api/v1/prompts/optimize", "POST", sess.id)
    cases_data: list[dict[str, Any]] = []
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
                "recorded_responses": tc.recorded_responses,
            }
            for tc in tcs
        ]

    result = optimize_prompt(
        payload.prompt,
        task_type=payload.task_type,
        mode=payload.mode,
        algorithm=payload.algorithm,
        max_iterations=payload.max_iterations,
        beam_width=payload.beam_width,
        strategies=payload.strategies,
        dataset_cases=cases_data,
    )
    trace.add_span("optimization_search", 12.0, attributes={"algorithm": payload.algorithm, "candidates": len(result["candidates"])})
    trace.persist(
        db,
        provider="internal",
        model_id=f"optimizer-{payload.algorithm}",
        evaluation_score=result["winner"]["dev_score"],
        allow_content_logging=sess.log_content,
    )
    result["trace_id"] = trace.trace_id
    return result


@router.post("/render")
def render_template_endpoint(payload: RenderTemplateRequest) -> dict[str, Any]:
    required = extract_template_variables(payload.template)
    rendered, missing = render_safe_template(payload.template, payload.variables)
    return {
        "required_variables": required,
        "missing_variables": missing,
        "valid": len(missing) == 0,
        "rendered": rendered,
    }


@router.get("")
def list_prompts(
    q: str | None = Query(default=None),
    sess: UserSession = Depends(get_or_create_session),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    query = db.query(PromptArtifact).filter(
        or_(PromptArtifact.session_id == sess.id, PromptArtifact.session_id == SYSTEM_SESSION)
    )
    if q:
        like = f"%{q}%"
        query = query.filter(or_(PromptArtifact.name.ilike(like), PromptArtifact.task_type.ilike(like)))
    prompts = query.order_by(PromptArtifact.updated_at.desc()).all()
    items = []
    for p in prompts:
        latest = p.versions[0] if p.versions else None
        items.append({
            "id": p.id,
            "name": p.name,
            "task_type": p.task_type,
            "description": p.description,
            "tags": p.tags,
            "is_builtin": p.is_builtin,
            "version_count": len(p.versions),
            "production_version_id": p.production_version_id,
            "latest_quality_score": latest.quality_score if latest else None,
            "latest_version_number": latest.version_number if latest else 0,
            "updated_at": p.updated_at.isoformat(),
        })
    return {"prompts": items, "count": len(items)}


@router.post("", status_code=201)
def create_prompt(
    payload: CreatePromptRequest,
    sess: UserSession = Depends(get_or_create_session),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    analysis = analyze_prompt(payload.content, payload.task_type)
    variables = extract_template_variables(payload.content)
    p = PromptArtifact(
        session_id=sess.id,
        name=payload.name,
        task_type=payload.task_type,
        description=payload.description,
        tags=payload.tags,
        is_builtin=False,
    )
    db.add(p)
    db.flush()
    v1 = PromptVersion(
        prompt_id=p.id,
        version_number=1,
        content=payload.content,
        system_prompt=payload.system_prompt,
        variables=variables,
        change_note=payload.change_note,
        tags=payload.tags,
        quality_score=analysis["overall_score"],
        is_production=False,
    )
    db.add(v1)
    db.commit()
    db.refresh(p)
    return {
        "id": p.id,
        "name": p.name,
        "task_type": p.task_type,
        "version_id": v1.id,
        "version_number": 1,
        "quality_score": v1.quality_score,
        "variables": variables,
    }


@router.get("/{prompt_id}/versions")
def list_prompt_versions(
    prompt_id: str,
    sess: UserSession = Depends(get_or_create_session),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    p = db.query(PromptArtifact).filter(
        PromptArtifact.id == prompt_id,
        or_(PromptArtifact.session_id == sess.id, PromptArtifact.is_builtin.is_(True)),
    ).first()
    if not p:
        raise HTTPException(status_code=404, detail="Prompt not found.")
    return {
        "prompt": {
            "id": p.id,
            "name": p.name,
            "task_type": p.task_type,
            "description": p.description,
            "tags": p.tags,
            "is_builtin": p.is_builtin,
            "production_version_id": p.production_version_id,
        },
        "versions": [
            {
                "id": v.id,
                "version_number": v.version_number,
                "content": v.content,
                "system_prompt": v.system_prompt,
                "variables": v.variables,
                "change_note": v.change_note,
                "tags": v.tags,
                "quality_score": v.quality_score,
                "is_production": v.is_production,
                "benchmark_run_id": v.benchmark_run_id,
                "created_at": v.created_at.isoformat(),
            }
            for v in p.versions
        ],
    }


@router.post("/{prompt_id}/versions", status_code=201)
def create_prompt_version(
    prompt_id: str,
    payload: CreateVersionRequest,
    sess: UserSession = Depends(get_or_create_session),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    p = db.query(PromptArtifact).filter(
        PromptArtifact.id == prompt_id,
        PromptArtifact.session_id == sess.id,
    ).first()
    if not p:
        raise HTTPException(status_code=404, detail="Prompt not found or read-only built-in prompt.")
    next_ver = (p.versions[0].version_number + 1) if p.versions else 1
    score = analyze_prompt(payload.content, p.task_type)["overall_score"]
    v = PromptVersion(
        prompt_id=p.id,
        version_number=next_ver,
        content=payload.content,
        system_prompt=payload.system_prompt,
        variables=extract_template_variables(payload.content),
        change_note=payload.change_note,
        tags=payload.tags,
        quality_score=score,
        is_production=payload.is_production,
    )
    if payload.is_production:
        for old in p.versions:
            old.is_production = False
    db.add(v)
    db.flush()
    if payload.is_production:
        p.production_version_id = v.id
    db.commit()
    return {
        "id": v.id,
        "version_number": v.version_number,
        "quality_score": v.quality_score,
        "is_production": v.is_production,
    }


@router.get("/{prompt_id}/diff")
def diff_prompt_versions(
    prompt_id: str,
    from_version: int = Query(..., ge=1),
    to_version: int = Query(..., ge=1),
    sess: UserSession = Depends(get_or_create_session),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    p = db.query(PromptArtifact).filter(
        PromptArtifact.id == prompt_id,
        or_(PromptArtifact.session_id == sess.id, PromptArtifact.is_builtin.is_(True)),
    ).first()
    if not p:
        raise HTTPException(status_code=404, detail="Prompt not found.")
    v_map = {v.version_number: v for v in p.versions}
    va = v_map.get(from_version)
    vb = v_map.get(to_version)
    if not va or not vb:
        raise HTTPException(status_code=404, detail="Requested version numbers not found.")
    diff_lines = list(
        difflib.unified_diff(
            va.content.splitlines(),
            vb.content.splitlines(),
            fromfile=f"v{from_version}",
            tofile=f"v{to_version}",
            lineterm="",
        )
    )
    return {
        "from_version": from_version,
        "to_version": to_version,
        "from_content": va.content,
        "to_content": vb.content,
        "from_score": va.quality_score,
        "to_score": vb.quality_score,
        "score_delta": round((vb.quality_score or 0) - (va.quality_score or 0), 1),
        "unified_diff": "\n".join(diff_lines),
    }


@router.delete("/{prompt_id}")
def delete_prompt(
    prompt_id: str,
    sess: UserSession = Depends(get_or_create_session),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    p = db.query(PromptArtifact).filter(
        PromptArtifact.id == prompt_id,
        PromptArtifact.session_id == sess.id,
        PromptArtifact.is_builtin.is_(False),
    ).first()
    if not p:
        raise HTTPException(status_code=404, detail="Prompt not found or cannot delete built-in artifact.")
    db.delete(p)
    db.commit()
    return {"status": "deleted", "id": prompt_id}
