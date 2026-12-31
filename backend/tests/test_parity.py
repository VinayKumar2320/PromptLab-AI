from __future__ import annotations

import json
from pathlib import Path

from backend.app.analyzers.prompt_doctor import analyze_prompt
from backend.app.evaluators.engine import evaluate_single_case
from backend.app.reliability.engine import run_reliability_suite
from backend.app.routing.router import IntelligentModelRouter

FIXTURES = json.loads(
    (Path(__file__).resolve().parents[2] / "shared" / "parity_fixtures.json").read_text(encoding="utf-8")
)


def test_python_parity_prompt_doctor():
    for case in FIXTURES["prompt_doctor_cases"]:
        res = analyze_prompt(case["prompt"], case["task_type"])
        if "expected_overall_score" in case:
            assert res["overall_score"] == case["expected_overall_score"]
        if "expected_min_score" in case:
            assert res["overall_score"] >= case["expected_min_score"]
        cats = {i["category"] for i in res["issues"]}
        for expected in case.get("expected_categories", []):
            assert expected in cats, f"{case['id']} missing {expected}"


def test_python_parity_evaluations():
    for case in FIXTURES["evaluation_cases"]:
        ev = evaluate_single_case(
            case["output"],
            expected_output=case["expected_output"],
            criteria=case["criteria"],
        )
        assert ev["passed"] is case["expected_passed"], case["id"]
        assert ev["score"] == case["expected_score"], case["id"]


def test_python_parity_routing():
    router = IntelligentModelRouter()
    for case in FIXTURES["routing_cases"]:
        d = router.select_model(case["prompt"], strategy=case["strategy"])
        assert d["sensitive_data_detected"] is case["expect_sensitive"]
        assert d["selected_provider"] in case["allowed_providers"]


def test_python_parity_reliability():
    for case in FIXTURES["reliability_cases"]:
        rep = run_reliability_suite(case["prompt"], sample_output=case.get("sample_output"))
        if case.get("expect_critical_failure"):
            assert rep["summary"]["critical_failures"] >= 1
