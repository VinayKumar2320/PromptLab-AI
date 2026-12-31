"""Reproducible deterministic infrastructure benchmark suite for PromptLab AI.

Measures:
- Prompt Doctor analysis latency (P50 / P95 / throughput)
- Evaluation engine throughput across 10, 50, 100, 500, and 1,000 test cases
- Model router selection latency & exact-match cache speedup
- Saves raw JSON + Markdown report with actual hardware/OS/runtime metadata.

Zero external LLM API calls are made; all workloads are deterministic.
"""

from __future__ import annotations

import json
import platform
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.app.analyzers.prompt_doctor import analyze_prompt  # noqa: E402
from backend.app.evaluators.engine import evaluate_single_case  # noqa: E402
from backend.app.optimizers.engine import optimize_prompt  # noqa: E402
from backend.app.routing.router import IntelligentModelRouter  # noqa: E402

SAMPLE_PROMPT = (
    "Could you please maybe summarize the following support ticket {{ticket}} "
    "briefly and concisely while also providing comprehensive detail?"
)


def pct(vals: list[float], p: float) -> float:
    return round(float(np.percentile(np.array(vals, dtype=np.float64), p)), 3)


def bench_prompt_doctor(iterations: int = 200) -> dict:
    lats = []
    for _ in range(iterations):
        t0 = time.perf_counter()
        analyze_prompt(SAMPLE_PROMPT, "summarization")
        lats.append((time.perf_counter() - t0) * 1000)
    return {
        "iterations": iterations,
        "p50_ms": pct(lats, 50),
        "p95_ms": pct(lats, 95),
        "mean_ms": round(float(np.mean(lats)), 3),
        "throughput_ops_per_sec": round(iterations / (sum(lats) / 1000), 1),
    }


def bench_evaluation_scaling(sizes: list[int]) -> list[dict]:
    results = []
    for n in sizes:
        t0 = time.perf_counter()
        for i in range(n):
            evaluate_single_case(
                f'{{"service":"svc-{i}","severity":"high","latency_ms":{200 + i}}}',
                expected_output=f'{{"service":"svc-{i}","severity":"high","latency_ms":{200 + i}}}',
                reference_context=f"Service svc-{i} reported high latency of {200 + i}ms.",
                criteria={"evaluators": ["json_valid", "required_fields", "semantic_similarity", "context_grounding"], "required_fields": ["service", "severity", "latency_ms"]},
            )
        elapsed_ms = (time.perf_counter() - t0) * 1000
        results.append({
            "case_count": n,
            "total_ms": round(elapsed_ms, 2),
            "ms_per_case": round(elapsed_ms / n, 4),
            "throughput_cases_per_sec": round(n / max(elapsed_ms / 1000, 1e-6), 1),
        })
    return results


def bench_router_and_cache(iterations: int = 200) -> dict:
    router = IntelligentModelRouter()
    select_lats = []
    for i in range(iterations):
        t0 = time.perf_counter()
        router.select_model(f"Classify enterprise ticket #{i} about billing", strategy="balanced")
        select_lats.append((time.perf_counter() - t0) * 1000)

    # Cache hit latency
    router.cache.store("bench", "m1", "demo", "repeat query text", "cached response", 0.002)
    cache_lats = []
    for _ in range(iterations):
        t0 = time.perf_counter()
        router.cache.lookup("bench", "m1", "repeat query text")
        cache_lats.append((time.perf_counter() - t0) * 1000)

    return {
        "routing_decision_p50_ms": pct(select_lats, 50),
        "routing_decision_p95_ms": pct(select_lats, 95),
        "cache_hit_p50_ms": pct(cache_lats, 50),
        "cache_hit_p95_ms": pct(cache_lats, 95),
    }


def bench_optimizer() -> dict:
    t0 = time.perf_counter()
    res = optimize_prompt(
        "Classify this email {{email}} maybe.",
        task_type="classification",
        mode="balanced",
        algorithm="beam",
        max_iterations=3,
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000
    return {
        "elapsed_ms": round(elapsed_ms, 2),
        "candidates_evaluated": len(res["candidates"]),
        "baseline_obj": res["baseline"]["objective_score"],
        "winner_obj": res["winner"]["objective_score"],
        "pareto_count": len(res["pareto_candidate_ids"]),
    }


def main() -> None:
    sizes = [10, 50, 100, 500, 1000]
    report = {
        "generated_at": datetime.now(UTC).isoformat(),
        "execution_mode": "deterministic_local_infrastructure_benchmark",
        "environment": {
            "platform": platform.platform(),
            "machine": platform.machine(),
            "python_version": platform.python_version(),
        },
        "prompt_doctor": bench_prompt_doctor(),
        "evaluation_scaling": bench_evaluation_scaling(sizes),
        "router_and_cache": bench_router_and_cache(),
        "optimizer_beam": bench_optimizer(),
    }

    out_dir = ROOT / "benchmarks" / "results"
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "latest.json"
    json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    md_lines = [
        "# PromptLab AI — Measured Deterministic Benchmarks",
        "",
        f"- **Generated:** `{report['generated_at']}`",
        f"- **Platform:** `{report['environment']['platform']}` ({report['environment']['machine']})",
        f"- **Python:** `{report['environment']['python_version']}`",
        "- **Workload:** Deterministic local infrastructure benchmarks (zero external API calls)",
        "",
        "## Prompt Doctor Latency",
        f"- P50: **{report['prompt_doctor']['p50_ms']} ms** | P95: **{report['prompt_doctor']['p95_ms']} ms** | Throughput: **{report['prompt_doctor']['throughput_ops_per_sec']} ops/s**",
        "",
        "## Evaluation Engine Scaling",
        "| Test Cases | Total (ms) | ms / Case | Throughput (cases/s) |",
        "|---:|---:|---:|---:|",
    ]
    for row in report["evaluation_scaling"]:
        md_lines.append(
            f"| {row['case_count']} | {row['total_ms']} | {row['ms_per_case']} | {row['throughput_cases_per_sec']} |"
        )
    md_lines.extend([
        "",
        "## Router & Exact-Match Cache",
        f"- Routing decision P50: **{report['router_and_cache']['routing_decision_p50_ms']} ms** | P95: **{report['router_and_cache']['routing_decision_p95_ms']} ms**",
        f"- Cache hit P50: **{report['router_and_cache']['cache_hit_p50_ms']} ms** | P95: **{report['router_and_cache']['cache_hit_p95_ms']} ms**",
        "",
        "## Beam Search Optimizer (3 iterations)",
        f"- Elapsed: **{report['optimizer_beam']['elapsed_ms']} ms** | Objective: **{report['optimizer_beam']['baseline_obj']} → {report['optimizer_beam']['winner_obj']}** | Pareto candidates: **{report['optimizer_beam']['pareto_count']}**",
    ])
    md_path = out_dir / "LATEST.md"
    md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
