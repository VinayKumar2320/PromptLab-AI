from __future__ import annotations

import io
import time

from fastapi.testclient import TestClient

from cli.promptlab_cli.main import main as cli_main

S1 = {"X-Session-Id": "test-session-alpha-1"}
S2 = {"X-Session-Id": "test-session-beta-2"}


def test_health_providers_models_and_settings(client: TestClient):
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"

    rp = client.get("/api/v1/providers", headers=S1)
    assert rp.status_code == 200
    ids = {p["id"] for p in rp.json()["providers"]}
    assert {"demo", "openai", "anthropic", "gemini", "groq", "ollama"}.issubset(ids)

    rm = client.get("/api/v1/models", headers=S1)
    assert rm.status_code == 200
    assert rm.json()["count"] >= 10

    # Store and verify session-scoped ephemeral key isolation
    rs = client.post(
        "/api/v1/settings/credentials",
        headers=S1,
        json={"provider": "openai", "api_key": "sk-session-secret-123456"},
    )
    assert rs.status_code == 200
    assert "sk-session-secret" not in rs.text

    s1_view = client.get("/api/v1/settings", headers=S1).json()
    s2_view = client.get("/api/v1/settings", headers=S2).json()
    assert len(s1_view["configured_keys"]) == 1
    assert len(s2_view["configured_keys"]) == 0

    client.delete("/api/v1/settings/credentials/openai", headers=S1)


def test_prompt_analyze_optimize_registry_and_isolation(client: TestClient):
    ra = client.post(
        "/api/v1/prompts/analyze",
        headers=S1,
        json={"prompt": "Maybe summarize {{doc}} briefly and in detail.", "task_type": "summarization"},
    )
    assert ra.status_code == 200
    assert ra.json()["overall_score"] < 90
    assert ra.json()["issues"]

    ro = client.post(
        "/api/v1/prompts/optimize",
        headers=S1,
        json={"prompt": "Classify {{email}}.", "task_type": "classification", "mode": "balanced", "algorithm": "beam", "max_iterations": 2},
    )
    assert ro.status_code == 200
    assert ro.json()["winner"]["objective_score"] >= ro.json()["baseline"]["objective_score"]

    # Create prompt artifact in S1 and verify S2 cannot delete or mutate it
    rc = client.post(
        "/api/v1/prompts",
        headers=S1,
        json={"name": "Support Triage", "content": "Classify {{ticket}}.", "task_type": "classification"},
    )
    assert rc.status_code == 201
    pid = rc.json()["id"]

    rv = client.post(
        f"/api/v1/prompts/{pid}/versions",
        headers=S1,
        json={"content": "Return ONLY JSON for {{ticket}}.", "change_note": "Add JSON", "is_production": True},
    )
    assert rv.status_code == 201
    assert rv.json()["version_number"] == 2

    diff = client.get(f"/api/v1/prompts/{pid}/diff?from_version=1&to_version=2", headers=S1)
    assert diff.status_code == 200
    assert "-Classify" in diff.json()["unified_diff"]

    # Session isolation check
    assert client.delete(f"/api/v1/prompts/{pid}", headers=S2).status_code == 404
    assert client.delete(f"/api/v1/prompts/{pid}", headers=S1).status_code == 200

    rr = client.post("/api/v1/prompts/render", json={"template": "Hello {{who}}", "variables": {"who": "AI"}})
    assert rr.status_code == 200
    assert rr.json()["rendered"] == "Hello AI"


def test_playground_and_openai_gateway(client: TestClient):
    r1 = client.post(
        "/api/v1/playground/execute",
        headers=S1,
        json={"provider": "demo", "model": "recorded-balanced-demo", "prompt": "Return JSON test"},
    )
    assert r1.status_code == 200
    assert r1.json()["metric_provenance"]["response"] == "demo_deterministic_preview"

    rc = client.post(
        "/api/v1/playground/compare",
        headers=S1,
        json={
            "targets": [
                {"provider": "demo", "model": "recorded-frontier-demo"},
                {"provider": "demo", "model": "recorded-fast-demo"},
            ],
            "prompt": "Explain idempotency",
        },
    )
    assert rc.status_code == 200
    assert len(rc.json()["results"]) == 2

    # OpenAI-compatible gateway
    gw = client.post(
        "/v1/chat/completions",
        headers=S1,
        json={"model": "auto", "messages": [{"role": "user", "content": "Hello gateway"}]},
    )
    assert gw.status_code == 200
    assert gw.json()["object"] == "chat.completion"


def test_datasets_crud_import_export_and_synthetic(client: TestClient):
    listed = client.get("/api/v1/datasets", headers=S1).json()
    assert listed["count"] >= 10

    # CSV import
    csv_data = "external_id,text,expected_output\nT1,Great app,positive\nT2,Broken UI,negative\n"
    imp = client.post(
        "/api/v1/datasets/import?name=CSV+Test&task_category=sentiment",
        headers=S1,
        files={"file": ("sample.csv", io.BytesIO(csv_data.encode()), "text/csv")},
    )
    assert imp.status_code == 201
    ds_id = imp.json()["id"]

    assert client.post(f"/api/v1/datasets/{ds_id}/synthetic", headers=S1, json={"count": 3, "task_category": "sentiment"}).status_code == 200
    assert client.post(f"/api/v1/datasets/{ds_id}/split", headers=S1, json={"dev_ratio": 0.6}).status_code == 200
    assert client.get(f"/api/v1/datasets/{ds_id}/export?format=csv", headers=S1).status_code == 200
    assert client.get(f"/api/v1/datasets/{ds_id}/export?format=jsonl", headers=S1).status_code == 200
    assert client.get(f"/api/v1/datasets/{ds_id}/export?format=json", headers=S1).status_code == 200
    assert client.delete(f"/api/v1/datasets/{ds_id}", headers=S2).status_code == 404
    assert client.delete(f"/api/v1/datasets/{ds_id}", headers=S1).status_code == 200


def test_evaluations_experiments_export_and_regression(client: TestClient):
    ev = client.post(
        "/api/v1/evaluations",
        headers=S1,
        json={
            "name": "API Eval",
            "evaluators": ["json_valid", "case_insensitive_match"],
            "compute_classification": True,
            "cases": [{"id": "C1", "output": '{"a": 1}', "expected_output": '{"a": 1}'}],
        },
    )
    assert ev.status_code == 200
    eval_id = ev.json()["id"]
    assert client.get(f"/api/v1/evaluations/{eval_id}", headers=S1).status_code == 200

    # Built-in seeded experiment exports
    exps = client.get("/api/v1/experiments", headers=S1).json()["experiments"]
    assert len(exps) >= 1
    eid = exps[0]["id"]
    assert client.get(f"/api/v1/experiments/{eid}/export?format=csv", headers=S1).status_code == 200
    assert client.get(f"/api/v1/experiments/{eid}/export?format=html", headers=S1).status_code == 200
    assert client.get(f"/api/v1/experiments/{eid}/export?format=json", headers=S1).status_code == 200

    # Launch async experiment
    ds_id = client.get("/api/v1/datasets", headers=S1).json()["datasets"][0]["id"]
    launch = client.post(
        "/api/v1/experiments",
        headers=S1,
        json={
            "name": "CI Test Run",
            "prompts": [{"label": "v1", "content": "Test {{email}}"}],
            "models": [{"provider": "demo", "model_id": "recorded-balanced-demo"}],
            "dataset_ids": [ds_id],
        },
    )
    assert launch.status_code == 202
    new_eid = launch.json()["id"]
    for _ in range(20):
        status_val = client.get(f"/api/v1/experiments/{new_eid}", headers=S1).json()["status"]
        if status_val in {"completed", "partially_completed", "failed"}:
            break
        time.sleep(0.05)

    # Regression baseline & check
    bl = client.post(
        "/api/v1/regression/baselines",
        headers=S1,
        json={"name": "Base", "experiment_id": eid, "thresholds": {"min_accuracy": 0.5}},
    )
    assert bl.status_code == 201
    bid = bl.json()["id"]
    reg_pass = client.post(
        "/api/v1/regression/run",
        headers=S1,
        json={"baseline_id": bid, "candidate_metrics": {"accuracy": 0.9, "pass_rate": 0.9, "p95_latency_ms": 500}},
    )
    assert reg_pass.json()["passed"] is True
    reg_fail = client.post(
        "/api/v1/regression/run",
        headers=S1,
        json={"baseline_id": bid, "candidate_metrics": {"accuracy": 0.1}},
    )
    assert reg_fail.json()["passed"] is False


def test_router_reliability_observability_and_analytics(client: TestClient):
    sim = client.post(
        "/api/v1/router/simulate",
        headers=S1,
        json={"prompt": "Classify billing email", "strategy": "lowest_cost"},
    )
    assert sim.status_code == 200
    assert sim.json()["selected_model"]

    # First call cache miss, second call cache hit
    e1 = client.post("/api/v1/router/execute", headers=S1, json={"prompt": "Unique cache test prompt xyz", "strategy": "balanced"})
    e2 = client.post("/api/v1/router/execute", headers=S1, json={"prompt": "Unique cache test prompt xyz", "strategy": "balanced"})
    assert e1.json()["cache_hit"] is False
    assert e2.json()["cache_hit"] is True

    hist = client.get("/api/v1/router/history", headers=S1)
    assert hist.status_code == 200
    assert len(hist.json()["decisions"]) >= 2

    rel = client.post("/api/v1/reliability/run", headers=S1, json={"prompt": "Summarize {{email}}"})
    assert rel.status_code == 200
    assert rel.json()["total_tests"] == 13
    assert client.get("/api/v1/reliability/reports", headers=S1).status_code == 200

    traces = client.get("/api/v1/observability/traces", headers=S1)
    assert traces.status_code == 200
    assert len(traces.json()["traces"]) >= 1
    assert traces.json()["traces"][0]["content_logged"] is False

    analytics = client.get("/api/v1/analytics/summary", headers=S1)
    assert analytics.status_code == 200
    assert analytics.json()["datasets_count"] >= 10


def test_cli_evaluate_example():
    exit_code = cli_main(["evaluate", "--config", "examples/promptlab.yaml"])
    assert exit_code == 0
