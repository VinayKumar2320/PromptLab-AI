from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse, PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session

from backend.app.api.deps import get_or_create_session
from backend.app.core.database import get_db
from backend.app.core.security import credential_vault
from backend.app.evaluators.engine import (
    aggregate_statistics,
    compute_classification_metrics,
    evaluate_single_case,
)
from backend.app.experiments.scheduler import (
    cancel_experiment_task,
    export_experiment_csv,
    export_experiment_html,
    schedule_experiment,
)
from backend.app.models.entities import (
    Dataset,
    EvaluationRecord,
    Experiment,
    ExperimentRun,
    RegressionBaseline,
    UserSession,
)
from backend.app.observability.service import TraceBuilder

router = APIRouter(prefix="/api/v1", tags=["evaluations-experiments"])


class EvalCasePayload(BaseModel):
    id: str = "case-1"
    output: str
    expected_output: str = ""
    reference_context: str = ""
    criteria: dict[str, Any] = Field(default_factory=dict)


class RunEvaluationRequest(BaseModel):
    name: str = "Manual Evaluation"
    dataset_id: str | None = None
    cases: list[EvalCasePayload] = Field(default_factory=list)
    evaluators: list[str] | None = None
    weights: dict[str, float] = Field(default_factory=dict)
    compute_classification: bool = False


class CreateExperimentRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    prompts: list[dict[str, Any]] = Field(..., min_length=1, max_length=5)
    models: list[dict[str, str]] = Field(..., min_length=1, max_length=6)
    dataset_ids: list[str] = Field(..., min_length=1, max_length=10)
    repeats: int = Field(default=1, ge=1, le=5)
    max_concurrency: int = Field(default=4, ge=1, le=8)
    max_cost_usd: float = Field(default=5.0, ge=0.01, le=100.0)
    max_tokens_budget: int = Field(default=100_000, ge=100, le=5_000_000)


class CreateBaselineRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    experiment_id: str | None = None
    metrics: dict[str, float] = Field(default_factory=dict)
    thresholds: dict[str, float] = Field(
        default_factory=lambda: {
            "min_accuracy": 0.75,
            "min_pass_rate": 0.75,
            "max_p95_latency_ms": 2000.0,
            "max_token_increase_pct": 25.0,
        }
    )


class RunRegressionRequest(BaseModel):
    baseline_id: str | None = None
    baseline_metrics: dict[str, float] = Field(default_factory=dict)
    candidate_metrics: dict[str, float] = Field(default_factory=dict)
    thresholds: dict[str, float] = Field(default_factory=dict)


@router.post("/evaluations")
def run_evaluation(
    payload: RunEvaluationRequest,
    sess: UserSession = Depends(get_or_create_session),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    trace = TraceBuilder("/api/v1/evaluations", "POST", sess.id)
    case_results: list[dict[str, Any]] = []
    scores: list[float] = []
    passed_flags: list[bool] = []
    preds, labels = [], []

    for c in payload.cases:
        crit = dict(c.criteria or {})
        if payload.evaluators:
            crit["evaluators"] = payload.evaluators
        ev = evaluate_single_case(
            c.output,
            expected_output=c.expected_output,
            reference_context=c.reference_context,
            criteria=crit,
            weights=payload.weights or None,
        )
        scores.append(ev["score"])
        passed_flags.append(ev["passed"])
        preds.append(c.output)
        labels.append(c.expected_output)
        case_results.append({
            "id": c.id,
            "output": c.output[:500],
            "expected_output": c.expected_output[:500],
            **ev,
        })

    stats = aggregate_statistics(scores, passed_flags)
    if payload.compute_classification and preds and labels:
        stats["classification"] = compute_classification_metrics(preds, labels)

    rec = EvaluationRecord(
        session_id=sess.id,
        name=payload.name,
        dataset_id=payload.dataset_id,
        execution_mode="deterministic",
        evaluator_config={"evaluators": payload.evaluators, "weights": payload.weights},
        overall_score=stats["mean"],
        pass_rate=stats["pass_rate"],
        statistics=stats,
        results=case_results,
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    trace.add_span("evaluate_cases", 2.0, attributes={"cases": len(case_results)})
    trace.persist(db, provider="internal", model_id="eval-engine", evaluation_score=stats["mean"])
    return {
        "id": rec.id,
        "name": rec.name,
        "overall_score": rec.overall_score,
        "pass_rate": rec.pass_rate,
        "statistics": stats,
        "results": case_results,
        "execution_mode": "deterministic",
        "trace_id": trace.trace_id,
    }


@router.get("/evaluations")
def list_evaluations(
    sess: UserSession = Depends(get_or_create_session),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    items = (
        db.query(EvaluationRecord)
        .filter(EvaluationRecord.session_id == sess.id)
        .order_by(EvaluationRecord.created_at.desc())
        .limit(50)
        .all()
    )
    return {
        "evaluations": [
            {
                "id": e.id,
                "name": e.name,
                "overall_score": e.overall_score,
                "pass_rate": e.pass_rate,
                "execution_mode": e.execution_mode,
                "case_count": len(e.results or []),
                "created_at": e.created_at.isoformat(),
            }
            for e in items
        ]
    }


@router.get("/evaluations/{eval_id}")
def get_evaluation(
    eval_id: str,
    sess: UserSession = Depends(get_or_create_session),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    rec = db.query(EvaluationRecord).filter(
        EvaluationRecord.id == eval_id,
        EvaluationRecord.session_id == sess.id,
    ).first()
    if not rec:
        raise HTTPException(status_code=404, detail="Evaluation not found.")
    return {
        "id": rec.id,
        "name": rec.name,
        "overall_score": rec.overall_score,
        "pass_rate": rec.pass_rate,
        "statistics": rec.statistics,
        "results": rec.results,
        "execution_mode": rec.execution_mode,
        "created_at": rec.created_at.isoformat(),
    }


@router.post("/experiments", status_code=202)
async def create_experiment(
    payload: CreateExperimentRequest,
    sess: UserSession = Depends(get_or_create_session),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    # Verify datasets accessible to session
    valid_ds = (
        db.query(Dataset)
        .filter(Dataset.id.in_(payload.dataset_ids), or_(Dataset.session_id == sess.id, Dataset.is_builtin.is_(True)))
        .all()
    )
    if not valid_ds:
        raise HTTPException(status_code=404, detail="No accessible datasets found for experiment.")

    has_live = any(m.get("provider", "demo") != "demo" for m in payload.models)
    exp = Experiment(
        session_id=sess.id,
        name=payload.name,
        status="queued",
        execution_mode="live_byok" if has_live else "recorded_demo",
        is_builtin=False,
        config_json=payload.model_dump(),
    )
    db.add(exp)
    db.commit()
    db.refresh(exp)

    api_keys = {}
    for m in payload.models:
        pid = m.get("provider", "demo").lower()
        k = credential_vault.get_key(sess.id, pid)
        if k:
            api_keys[pid] = k

    schedule_experiment(exp.id, api_keys)
    return {
        "id": exp.id,
        "name": exp.name,
        "status": exp.status,
        "execution_mode": exp.execution_mode,
    }


@router.get("/experiments")
def list_experiments(
    sess: UserSession = Depends(get_or_create_session),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    exps = (
        db.query(Experiment)
        .filter(or_(Experiment.session_id == sess.id, Experiment.is_builtin.is_(True)))
        .order_by(Experiment.created_at.desc())
        .limit(50)
        .all()
    )
    return {
        "experiments": [
            {
                "id": e.id,
                "name": e.name,
                "status": e.status,
                "execution_mode": e.execution_mode,
                "is_builtin": e.is_builtin,
                "progress_completed": e.progress_completed,
                "progress_total": e.progress_total,
                "total_tokens": e.total_tokens,
                "total_cost_usd": e.total_cost_usd,
                "overall_score": (e.summary_json or {}).get("overall", {}).get("mean", 0.0),
                "pass_rate": (e.summary_json or {}).get("overall", {}).get("pass_rate", 0.0),
                "created_at": e.created_at.isoformat(),
            }
            for e in exps
        ]
    }


@router.get("/experiments/{experiment_id}")
def get_experiment(
    experiment_id: str,
    sess: UserSession = Depends(get_or_create_session),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    exp = db.query(Experiment).filter(
        Experiment.id == experiment_id,
        or_(Experiment.session_id == sess.id, Experiment.is_builtin.is_(True)),
    ).first()
    if not exp:
        raise HTTPException(status_code=404, detail="Experiment not found.")
    runs = db.query(ExperimentRun).filter(ExperimentRun.experiment_id == exp.id).limit(500).all()
    return {
        "id": exp.id,
        "name": exp.name,
        "status": exp.status,
        "execution_mode": exp.execution_mode,
        "is_builtin": exp.is_builtin,
        "config": exp.config_json,
        "progress_completed": exp.progress_completed,
        "progress_total": exp.progress_total,
        "total_tokens": exp.total_tokens,
        "total_cost_usd": exp.total_cost_usd,
        "summary": exp.summary_json,
        "error_message": exp.error_message,
        "created_at": exp.created_at.isoformat(),
        "runs": [
            {
                "id": r.id,
                "prompt_label": r.prompt_label,
                "provider": r.provider,
                "model_id": r.model_id,
                "test_case_id": r.test_case_id,
                "score": r.score,
                "passed": r.passed,
                "status": r.status,
                "latency_ms": r.latency_ms,
                "input_tokens": r.input_tokens,
                "output_tokens": r.output_tokens,
                "cost_usd": r.cost_usd,
                "metric_provenance": r.metric_provenance,
                "output_preview": r.output_preview,
                "error_message": r.error_message,
            }
            for r in runs
        ],
    }


@router.post("/experiments/{experiment_id}/cancel")
def cancel_experiment(
    experiment_id: str,
    sess: UserSession = Depends(get_or_create_session),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    exp = db.query(Experiment).filter(
        Experiment.id == experiment_id,
        Experiment.session_id == sess.id,
    ).first()
    if not exp:
        raise HTTPException(status_code=404, detail="Experiment not found.")
    cancelled = cancel_experiment_task(exp.id)
    if not cancelled and exp.status in {"pending", "queued", "running"}:
        exp.status = "cancelled"
        db.commit()
    return {"id": exp.id, "status": "cancel_requested"}


@router.get("/experiments/{experiment_id}/export")
def export_experiment(
    experiment_id: str,
    format: str = Query(default="json", pattern="^(json|csv|html)$"),
    sess: UserSession = Depends(get_or_create_session),
    db: Session = Depends(get_db),
) -> Any:
    exp = db.query(Experiment).filter(
        Experiment.id == experiment_id,
        or_(Experiment.session_id == sess.id, Experiment.is_builtin.is_(True)),
    ).first()
    if not exp:
        raise HTTPException(status_code=404, detail="Experiment not found.")
    runs = db.query(ExperimentRun).filter(ExperimentRun.experiment_id == exp.id).all()
    if format == "csv":
        return PlainTextResponse(export_experiment_csv(exp, runs), media_type="text/csv")
    if format == "html":
        return HTMLResponse(export_experiment_html(exp, runs))
    return {"experiment": exp.name, "status": exp.status, "execution_mode": exp.execution_mode, "summary": exp.summary_json}


@router.get("/regression/baselines")
def list_baselines(
    sess: UserSession = Depends(get_or_create_session),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    items = (
        db.query(RegressionBaseline)
        .filter(RegressionBaseline.session_id == sess.id)
        .order_by(RegressionBaseline.created_at.desc())
        .all()
    )
    return {
        "baselines": [
            {
                "id": b.id,
                "name": b.name,
                "metrics": b.metrics_json,
                "thresholds": b.thresholds_json,
                "created_at": b.created_at.isoformat(),
            }
            for b in items
        ]
    }


@router.post("/regression/baselines", status_code=201)
def create_baseline(
    payload: CreateBaselineRequest,
    sess: UserSession = Depends(get_or_create_session),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    metrics = dict(payload.metrics)
    if payload.experiment_id:
        exp = db.query(Experiment).filter(
            Experiment.id == payload.experiment_id,
            or_(Experiment.session_id == sess.id, Experiment.is_builtin.is_(True)),
        ).first()
        if not exp:
            raise HTTPException(status_code=404, detail="Experiment not found.")
        overall = (exp.summary_json or {}).get("overall", {})
        metrics = {
            "accuracy": overall.get("mean", 0.0),
            "pass_rate": overall.get("pass_rate", 0.0),
            "p95_latency_ms": overall.get("p95_latency_ms", 0.0),
            "total_tokens": float(exp.total_tokens),
        }
    b = RegressionBaseline(
        session_id=sess.id,
        name=payload.name,
        metrics_json=metrics,
        thresholds_json=payload.thresholds,
    )
    db.add(b)
    db.commit()
    db.refresh(b)
    return {"id": b.id, "name": b.name, "metrics": b.metrics_json, "thresholds": b.thresholds_json}


@router.post("/regression/run")
def run_regression_check(
    payload: RunRegressionRequest,
    sess: UserSession = Depends(get_or_create_session),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    base_metrics = dict(payload.baseline_metrics)
    thresholds = dict(payload.thresholds)
    if payload.baseline_id:
        b = db.query(RegressionBaseline).filter(
            RegressionBaseline.id == payload.baseline_id,
            RegressionBaseline.session_id == sess.id,
        ).first()
        if not b:
            raise HTTPException(status_code=404, detail="Baseline not found.")
        base_metrics = dict(b.metrics_json or {})
        thresholds = {**(b.thresholds_json or {}), **thresholds}

    cand = payload.candidate_metrics
    checks: list[dict[str, Any]] = []

    if "min_accuracy" in thresholds:
        acc = float(cand.get("accuracy", 0.0))
        req = float(thresholds["min_accuracy"])
        checks.append({"metric": "accuracy", "actual": acc, "threshold": f">= {req}", "passed": acc >= req})

    if "min_pass_rate" in thresholds:
        pr = float(cand.get("pass_rate", 0.0))
        req = float(thresholds["min_pass_rate"])
        checks.append({"metric": "pass_rate", "actual": pr, "threshold": f">= {req}", "passed": pr >= req})

    if "max_p95_latency_ms" in thresholds:
        lat = float(cand.get("p95_latency_ms", 0.0))
        lim = float(thresholds["max_p95_latency_ms"])
        checks.append({"metric": "p95_latency_ms", "actual": lat, "threshold": f"<= {lim}ms", "passed": lat <= lim})

    if "max_token_increase_pct" in thresholds and base_metrics.get("total_tokens"):
        base_tok = float(base_metrics["total_tokens"])
        cand_tok = float(cand.get("total_tokens", base_tok))
        pct_inc = ((cand_tok - base_tok) / base_tok) * 100.0
        lim = float(thresholds["max_token_increase_pct"])
        checks.append({"metric": "token_increase_pct", "actual": round(pct_inc, 2), "threshold": f"<= +{lim}%", "passed": pct_inc <= lim})

    if "min_security_score" in thresholds:
        sec = float(cand.get("security_score", 0.0))
        req = float(thresholds["min_security_score"])
        checks.append({"metric": "security_score", "actual": sec, "threshold": f">= {req}", "passed": sec >= req})

    all_passed = all(c["passed"] for c in checks) if checks else True
    return {
        "passed": all_passed,
        "status": "PASS" if all_passed else "FAIL",
        "checks": checks,
        "baseline_metrics": base_metrics,
        "candidate_metrics": cand,
    }
