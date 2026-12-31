"""Engine 6: Asynchronous Experiment Scheduler & Benchmark Report Exporter."""

from __future__ import annotations

import asyncio
import csv
import html
import io
import time
from datetime import UTC, datetime
from typing import Any

from backend.app.core.database import SessionLocal
from backend.app.core.security import render_safe_template
from backend.app.evaluators.engine import aggregate_statistics, evaluate_single_case
from backend.app.models.entities import Experiment, ExperimentRun, TestCase
from backend.app.providers.adapters import estimate_cost_usd, get_provider
from backend.app.providers.base import ProviderRequest

# Track running asyncio tasks for clean cancellation
_RUNNING_TASKS: dict[str, asyncio.Task[None]] = {}


def cancel_experiment_task(experiment_id: str) -> bool:
    task = _RUNNING_TASKS.get(experiment_id)
    if task and not task.done():
        task.cancel()
        return True
    return False


def _compute_pareto_points(points: list[dict[str, Any]], metric_x: str, metric_y: str) -> list[str]:
    """Identify Pareto-optimal IDs minimizing metric_x (cost/latency) and maximizing metric_y (score)."""
    frontier: list[str] = []
    for a in points:
        dominated = False
        for b in points:
            if a["key"] == b["key"]:
                continue
            if (
                b[metric_x] <= a[metric_x]
                and b[metric_y] >= a[metric_y]
                and (b[metric_x] < a[metric_x] or b[metric_y] > a[metric_y])
            ):
                dominated = True
                break
        if not dominated:
            frontier.append(a["key"])
    return frontier


def build_experiment_summary(runs: list[ExperimentRun]) -> dict[str, Any]:
    if not runs:
        return {"by_model": [], "by_prompt": [], "overall": aggregate_statistics([], [])}

    by_model_map: dict[str, list[ExperimentRun]] = {}
    by_prompt_map: dict[str, list[ExperimentRun]] = {}
    for r in runs:
        mk = f"{r.provider}/{r.model_id}"
        by_model_map.setdefault(mk, []).append(r)
        by_prompt_map.setdefault(r.prompt_label, []).append(r)

    by_model: list[dict[str, Any]] = []
    for mk, grp in sorted(by_model_map.items()):
        scores = [r.score for r in grp]
        passed = [r.passed for r in grp]
        lats = [r.latency_ms for r in grp]
        stats = aggregate_statistics(scores, passed, lats)
        total_cost = sum(r.cost_usd for r in grp)
        total_tokens = sum(r.input_tokens + r.output_tokens for r in grp)
        success_n = max(1, sum(1 for p in passed if p))
        errors = sum(1 for r in grp if r.status == "error")
        by_model.append({
            "key": mk,
            "provider": grp[0].provider,
            "model_id": grp[0].model_id,
            "runs": len(grp),
            "avg_score": stats["mean"],
            "pass_rate": stats["pass_rate"],
            "error_rate": round(errors / len(grp), 4),
            "p50_latency_ms": stats["p50_latency_ms"],
            "p95_latency_ms": stats["p95_latency_ms"],
            "total_tokens": total_tokens,
            "total_cost_usd": round(total_cost, 6),
            "cost_per_request_usd": round(total_cost / len(grp), 7),
            "cost_per_success_usd": round(total_cost / success_n, 7),
            "throughput_rps": round(len(grp) / max(0.05, sum(lats) / 1000.0), 2),
        })

    by_prompt: list[dict[str, Any]] = []
    for pk, grp in sorted(by_prompt_map.items()):
        scores = [r.score for r in grp]
        passed = [r.passed for r in grp]
        lats = [r.latency_ms for r in grp]
        stats = aggregate_statistics(scores, passed, lats)
        by_prompt.append({
            "prompt_label": pk,
            "runs": len(grp),
            "avg_score": stats["mean"],
            "pass_rate": stats["pass_rate"],
            "total_cost_usd": round(sum(r.cost_usd for r in grp), 6),
            "p50_latency_ms": stats["p50_latency_ms"],
        })

    pareto_cost = _compute_pareto_points(by_model, "cost_per_request_usd", "avg_score")
    pareto_lat = _compute_pareto_points(by_model, "p50_latency_ms", "avg_score")
    for item in by_model:
        item["pareto_cost"] = item["key"] in pareto_cost
        item["pareto_latency"] = item["key"] in pareto_lat

    overall = aggregate_statistics(
        [r.score for r in runs],
        [r.passed for r in runs],
        [r.latency_ms for r in runs],
    )
    return {
        "overall": overall,
        "by_model": by_model,
        "by_prompt": by_prompt,
        "pareto_cost_keys": pareto_cost,
        "pareto_latency_keys": pareto_lat,
        "total_tokens": sum(r.input_tokens + r.output_tokens for r in runs),
        "total_cost_usd": round(sum(r.cost_usd for r in runs), 6),
        "failed_cases": [
            {
                "model": f"{r.provider}/{r.model_id}",
                "prompt": r.prompt_label,
                "case_id": r.test_case_id,
                "score": r.score,
                "error": r.error_message,
            }
            for r in runs if not r.passed or r.status == "error"
        ][:25],
    }


async def execute_experiment_job(
    experiment_id: str,
    api_keys: dict[str, str],
) -> None:
    """Async background runner with bounded concurrency, budget guard, and incremental persistence."""
    db = SessionLocal()
    try:
        exp = db.get(Experiment, experiment_id)
        if not exp:
            return
        exp.status = "running"
        exp.started_at = datetime.now(UTC)
        db.commit()

        cfg = exp.config_json or {}
        prompts: list[dict[str, Any]] = cfg.get("prompts", [])
        models: list[dict[str, str]] = cfg.get("models", [])
        dataset_ids: list[str] = cfg.get("dataset_ids", [])
        repeats = max(1, min(int(cfg.get("repeats", 1)), 5))
        max_concurrency = max(1, min(int(cfg.get("max_concurrency", 4)), 8))
        max_cost_usd = float(cfg.get("max_cost_usd", 5.0))
        max_tokens_budget = int(cfg.get("max_tokens_budget", 200_000))

        cases: list[TestCase] = (
            db.query(TestCase).filter(TestCase.dataset_id.in_(dataset_ids)).all()
            if dataset_ids
            else []
        )

        jobs: list[tuple[dict[str, Any], dict[str, str], TestCase, int]] = []
        for p in prompts:
            for m in models:
                for tc in cases:
                    for rep in range(repeats):
                        jobs.append((p, m, tc, rep))

        exp.progress_total = len(jobs)
        db.commit()

        semaphore = asyncio.Semaphore(max_concurrency)
        total_tokens = 0
        total_cost = 0.0
        completed = 0
        error_count = 0

        async def run_one(p: dict[str, Any], m: dict[str, str], tc: TestCase, rep: int) -> None:
            nonlocal total_tokens, total_cost, completed, error_count
            async with semaphore:
                if total_cost >= max_cost_usd or total_tokens >= max_tokens_budget:
                    error_count += 1
                    completed += 1
                    return

                prov_id = m.get("provider", "demo")
                model_id = m.get("model_id", "recorded-balanced-demo")
                rendered, _ = render_safe_template(p.get("content", ""), tc.input_variables or {})

                t0 = time.perf_counter()
                output = ""
                in_tok = 0
                out_tok = 0
                cost_usd = 0.0
                lat_ms = 0.0
                err_msg = None
                status_str = "completed"
                provenance = "recorded_benchmark"

                # Use recorded responses when running in recorded_demo mode
                recorded_map = tc.recorded_responses or {}
                if prov_id == "demo" and model_id in recorded_map:
                    rec = recorded_map[model_id]
                    if isinstance(rec, dict):
                        output = str(rec.get("output", ""))
                        in_tok = int(rec.get("input_tokens", 48))
                        out_tok = int(rec.get("output_tokens", 24))
                        lat_ms = float(rec.get("latency_ms", 420.0))
                        cost_usd = float(rec.get("cost_usd", estimate_cost_usd("demo", model_id, in_tok, out_tok)))
                    else:
                        output = str(rec)
                        in_tok, out_tok = 48, 24
                        lat_ms = 350.0
                    provenance = "recorded_benchmark"
                    await asyncio.sleep(0.005)
                else:
                    try:
                        adapter = get_provider(prov_id)
                        req = ProviderRequest(
                            provider=prov_id,
                            model=model_id,
                            prompt=rendered,
                            system_prompt=p.get("system_prompt", ""),
                            api_key=api_keys.get(prov_id),
                            max_tokens=512,
                            timeout_seconds=30.0,
                        )
                        resp = await adapter.generate(req)
                        output = resp.output
                        in_tok = resp.input_tokens
                        out_tok = resp.output_tokens
                        lat_ms = resp.latency_ms or round((time.perf_counter() - t0) * 1000, 2)
                        cost_usd = resp.estimated_cost_usd
                        if resp.status == "error":
                            status_str = "error"
                            err_msg = resp.error_message
                            error_count += 1
                        provenance = resp.metric_provenance.get("response", "live_inference")
                    except Exception as exc:
                        status_str = "error"
                        err_msg = str(exc)
                        error_count += 1
                        lat_ms = round((time.perf_counter() - t0) * 1000, 2)

                ev = evaluate_single_case(
                    output,
                    expected_output=tc.expected_output,
                    reference_context=tc.reference_context,
                    criteria=tc.evaluation_criteria,
                )
                run_row = ExperimentRun(
                    experiment_id=exp.id,
                    prompt_label=p.get("label", "prompt-v1"),
                    prompt_version_id=p.get("version_id"),
                    provider=prov_id,
                    model_id=model_id,
                    dataset_id=tc.dataset_id,
                    test_case_id=tc.external_id,
                    repeat_index=rep,
                    score=ev["score"] if status_str == "completed" else 0.0,
                    passed=ev["passed"] if status_str == "completed" else False,
                    status=status_str,
                    latency_ms=lat_ms,
                    input_tokens=in_tok,
                    output_tokens=out_tok,
                    cost_usd=cost_usd,
                    metric_provenance=provenance,
                    evaluator_scores={r["evaluator"]: r["score"] for r in ev["evaluator_results"]},
                    output_preview=output[:300],
                    error_message=err_msg,
                )
                db.add(run_row)
                total_tokens += in_tok + out_tok
                total_cost += cost_usd
                completed += 1
                exp.progress_completed = completed
                exp.total_tokens = total_tokens
                exp.total_cost_usd = round(total_cost, 6)
                db.commit()

        for chunk_start in range(0, len(jobs), max_concurrency):
            chunk = jobs[chunk_start : chunk_start + max_concurrency]
            await asyncio.gather(*(run_one(*j) for j in chunk))

        all_runs = db.query(ExperimentRun).filter(ExperimentRun.experiment_id == exp.id).all()
        exp.summary_json = build_experiment_summary(all_runs)
        exp.completed_at = datetime.now(UTC)
        if error_count == 0:
            exp.status = "completed"
        elif error_count < len(jobs):
            exp.status = "partially_completed"
        else:
            exp.status = "failed"
        db.commit()
    except asyncio.CancelledError:
        exp = db.get(Experiment, experiment_id)
        if exp:
            exp.status = "cancelled"
            exp.completed_at = datetime.now(UTC)
            db.commit()
    except Exception as exc:
        exp = db.get(Experiment, experiment_id)
        if exp:
            exp.status = "failed"
            exp.error_message = str(exc)
            exp.completed_at = datetime.now(UTC)
            db.commit()
    finally:
        _RUNNING_TASKS.pop(experiment_id, None)
        db.close()


def schedule_experiment(experiment_id: str, api_keys: dict[str, str]) -> None:
    task = asyncio.create_task(execute_experiment_job(experiment_id, api_keys))
    _RUNNING_TASKS[experiment_id] = task


def export_experiment_csv(exp: Experiment, runs: list[ExperimentRun]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "experiment_id", "prompt_label", "provider", "model_id", "test_case_id",
        "repeat", "score", "passed", "status", "latency_ms", "input_tokens",
        "output_tokens", "cost_usd", "provenance", "error",
    ])
    for r in runs:
        writer.writerow([
            exp.id, r.prompt_label, r.provider, r.model_id, r.test_case_id,
            r.repeat_index, r.score, r.passed, r.status, r.latency_ms,
            r.input_tokens, r.output_tokens, r.cost_usd, r.metric_provenance,
            r.error_message or "",
        ])
    return buf.getvalue()


def export_experiment_html(exp: Experiment, runs: list[ExperimentRun]) -> str:
    summary = exp.summary_json or {}
    rows_html = "\n".join(
        f"<tr><td>{html.escape(r.prompt_label)}</td>"
        f"<td>{html.escape(r.provider)}/{html.escape(r.model_id)}</td>"
        f"<td>{html.escape(r.test_case_id)}</td>"
        f"<td>{r.score:.3f}</td>"
        f"<td>{'PASS' if r.passed else 'FAIL'}</td>"
        f"<td>{r.latency_ms:.1f} ms</td>"
        f"<td>{r.input_tokens + r.output_tokens}</td>"
        f"<td>${r.cost_usd:.6f}</td></tr>"
        for r in runs[:500]
    )
    overall = summary.get("overall", {})
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>PromptLab AI Report — {html.escape(exp.name)}</title>
<style>
body{{font-family:-apple-system,BlinkMacSystemFont,Segoe UI,sans-serif;max-width:1100px;margin:2rem auto;padding:0 1rem;color:#0f172a;background:#f8fafc}}
h1{{margin-bottom:.25rem}} .meta{{color:#475569;margin-bottom:1.5rem}}
.cards{{display:grid;grid-template-columns:repeat(4,1fr);gap:1rem;margin-bottom:1.5rem}}
.card{{background:#fff;border:1px solid #e2e8f0;border-radius:8px;padding:1rem}}
.val{{font-size:1.4rem;font-weight:700}}
table{{width:100%;border-collapse:collapse;background:#fff;border:1px solid #e2e8f0;font-size:.875rem}}
th,td{{padding:.5rem .75rem;border-bottom:1px solid #e2e8f0;text-align:left}}
th{{background:#f1f5f9}}
</style></head><body>
<h1>{html.escape(exp.name)}</h1>
<div class="meta">PromptLab AI Benchmark Report · Status: <strong>{html.escape(exp.status)}</strong> · Mode: <strong>{html.escape(exp.execution_mode)}</strong></div>
<div class="cards">
<div class="card"><div>Mean Score</div><div class="val">{overall.get('mean', 0):.3f}</div></div>
<div class="card"><div>Pass Rate</div><div class="val">{overall.get('pass_rate', 0)*100:.1f}%</div></div>
<div class="card"><div>P95 Latency</div><div class="val">{overall.get('p95_latency_ms', 0):.0f} ms</div></div>
<div class="card"><div>Total Cost</div><div class="val">${exp.total_cost_usd:.5f}</div></div>
</div>
<table><thead><tr><th>Prompt</th><th>Model</th><th>Case</th><th>Score</th><th>Result</th><th>Latency</th><th>Tokens</th><th>Cost</th></tr></thead>
<tbody>{rows_html}</tbody></table>
<p style="color:#64748b;font-size:.75rem;margin-top:1rem">Generated by PromptLab AI. Provenance metrics distinguish recorded benchmark outputs from live API inference.</p>
</body></html>"""
