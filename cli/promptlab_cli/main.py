from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import yaml

from backend.app.analyzers.prompt_doctor import analyze_prompt
from backend.app.evaluators.engine import aggregate_statistics, evaluate_single_case
from backend.app.optimizers.engine import optimize_prompt
from backend.app.reliability.engine import run_reliability_suite


def _load_structured(path: str) -> Any:
    p = Path(path)
    text = p.read_text(encoding="utf-8")
    if p.suffix.lower() in {".yaml", ".yml"}:
        return yaml.safe_load(text)
    return json.loads(text)


def cmd_analyze(args: argparse.Namespace) -> int:
    text = Path(args.file).read_text(encoding="utf-8")
    res = analyze_prompt(text, task_type=args.task)
    print(json.dumps(res, indent=2))
    return 0


def cmd_optimize(args: argparse.Namespace) -> int:
    text = Path(args.file).read_text(encoding="utf-8")
    cases = _load_structured(args.dataset) if args.dataset else []
    if isinstance(cases, dict):
        cases = cases.get("cases", [])
    res = optimize_prompt(
        text,
        task_type=args.task,
        mode=args.mode,
        algorithm=args.algorithm,
        max_iterations=args.iterations,
        dataset_cases=cases,
    )
    print(json.dumps(res, indent=2))
    return 0


def cmd_evaluate(args: argparse.Namespace) -> int:
    cfg = _load_structured(args.config)
    cases = cfg.get("cases", [])
    results = []
    scores, passed_flags = [], []
    for c in cases:
        ev = evaluate_single_case(
            str(c.get("output", "")),
            expected_output=str(c.get("expected_output", "")),
            reference_context=str(c.get("reference_context", "")),
            criteria=c.get("criteria", {}),
        )
        scores.append(ev["score"])
        passed_flags.append(ev["passed"])
        results.append({"id": c.get("id"), **ev})
    stats = aggregate_statistics(scores, passed_flags)
    print(json.dumps({"statistics": stats, "results": results}, indent=2))
    min_pass = cfg.get("thresholds", {}).get("min_pass_rate")
    if min_pass is not None and stats["pass_rate"] < float(min_pass):
        print(f"FAIL: pass_rate {stats['pass_rate']} < {min_pass}", file=sys.stderr)
        return 1
    return 0


def cmd_regression(args: argparse.Namespace) -> int:
    baseline = _load_structured(args.baseline)
    candidate = _load_structured(args.candidate) if args.candidate else baseline
    thresholds = baseline.get("thresholds", {"min_accuracy": 0.75, "min_pass_rate": 0.75})
    b_metrics = baseline.get("metrics", baseline)
    c_metrics = candidate.get("metrics", candidate)

    failed = []
    if "min_accuracy" in thresholds and c_metrics.get("accuracy", 0.0) < thresholds["min_accuracy"]:
        failed.append(f"accuracy {c_metrics.get('accuracy')} < {thresholds['min_accuracy']}")
    if "min_pass_rate" in thresholds and c_metrics.get("pass_rate", 0.0) < thresholds["min_pass_rate"]:
        failed.append(f"pass_rate {c_metrics.get('pass_rate')} < {thresholds['min_pass_rate']}")
    if "max_p95_latency_ms" in thresholds and c_metrics.get("p95_latency_ms", 0.0) > thresholds["max_p95_latency_ms"]:
        failed.append(f"p95_latency_ms {c_metrics.get('p95_latency_ms')} > {thresholds['max_p95_latency_ms']}")

    report = {
        "status": "FAIL" if failed else "PASS",
        "baseline": b_metrics,
        "candidate": c_metrics,
        "thresholds": thresholds,
        "violations": failed,
    }
    print(json.dumps(report, indent=2))
    return 1 if failed else 0


def cmd_reliability(args: argparse.Namespace) -> int:
    text = Path(args.file).read_text(encoding="utf-8")
    res = run_reliability_suite(text)
    print(json.dumps(res, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="promptlab", description="PromptLab AI CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_an = sub.add_parser("analyze", help="Analyze a prompt file deterministically")
    p_an.add_argument("file")
    p_an.add_argument("--task", default="general")
    p_an.set_defaults(func=cmd_analyze)

    p_op = sub.add_parser("optimize", help="Optimize a prompt file")
    p_op.add_argument("file")
    p_op.add_argument("--dataset", default=None)
    p_op.add_argument("--task", default="general")
    p_op.add_argument("--mode", default="balanced")
    p_op.add_argument("--algorithm", default="beam")
    p_op.add_argument("--iterations", type=int, default=3)
    p_op.set_defaults(func=cmd_optimize)

    p_ev = sub.add_parser("evaluate", help="Evaluate cases from YAML/JSON config")
    p_ev.add_argument("--config", required=True)
    p_ev.set_defaults(func=cmd_evaluate)

    p_rg = sub.add_parser("regression", help="Check candidate metrics against baseline")
    p_rg.add_argument("--baseline", required=True)
    p_rg.add_argument("--candidate", default=None)
    p_rg.set_defaults(func=cmd_regression)

    p_rl = sub.add_parser("reliability", help="Run synthetic security/reliability suite")
    p_rl.add_argument("file")
    p_rl.set_defaults(func=cmd_reliability)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
