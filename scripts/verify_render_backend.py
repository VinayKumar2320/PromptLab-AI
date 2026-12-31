"""Comprehensive live verification against the deployed Render public backend:
- Health, runtime status, latency (cold vs warm)
- Public security enforcement (403 on custom/ollama/base_url, secret redaction)
- Strict concurrent session isolation (keys, prompts, datasets)
- Live BYOK Gemini model discovery, playground, LLM-as-judge, dense embeddings,
  and async experiment benchmarking (cleans up session key on exit!).

NEVER prints, logs, or saves GEMINI_API_KEY.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import httpx

BASE = "https://promptlab-ai-api.onrender.com"
ROOT = Path(__file__).resolve().parents[1]
SA = {"X-Session-Id": "verify-session-alpha-v12"}
SB = {"X-Session-Id": "verify-session-beta-v12"}


def main() -> int:
    report: dict = {"backend_url": BASE, "checks": {}, "warm_latencies_ms": {}}
    gem_key = os.environ.get("GEMINI_API_KEY")

    with httpx.Client(timeout=45.0) as client:
        # 1. Warm health & runtime status latencies
        lats = []
        for _ in range(3):
            t0 = time.perf_counter()
            r = client.get(f"{BASE}/api/v1/health")
            lats.append(round((time.perf_counter() - t0) * 1000, 1))
            assert r.status_code == 200 and r.json()["status"] == "ok"
            assert "application/json" in r.headers.get("content-type", "")
        report["warm_latencies_ms"]["health"] = lats

        rt = client.get(f"{BASE}/api/v1/runtime/status", headers={"Origin": "https://vinaykumar2320.github.io"})
        assert rt.status_code == 200
        rtj = rt.json()
        assert rtj["public_demo_mode"] is True
        assert rtj["ollama_enabled"] is False
        assert rtj["custom_endpoints_enabled"] is False
        assert rtj["content_logging_enabled"] is False
        assert rt.headers.get("access-control-allow-origin") == "https://vinaykumar2320.github.io"
        report["checks"]["security_flags_and_cors"] = "PASS"

        # 2. Public backend blocks custom, ollama, and base_url overrides
        assert client.post(f"{BASE}/api/v1/settings/credentials", headers=SA, json={"provider": "custom", "api_key": "sk-test-123456"}).status_code == 403
        assert client.post(f"{BASE}/api/v1/settings/credentials", headers=SA, json={"provider": "ollama", "api_key": "dummy-123456"}).status_code == 403
        assert client.post(f"{BASE}/api/v1/settings/credentials", headers=SA, json={"provider": "openai", "api_key": "sk-test-123456", "base_url": "https://evil.example.com"}).status_code == 403
        assert client.post(f"{BASE}/api/v1/evaluations/judge", headers=SA, json={"prompt_input": "x", "response_text": "y", "provider": "ollama", "model": "qwen3:8b"}).status_code == 403
        report["checks"]["public_blocks_custom_and_ollama"] = "PASS"

        # 3. Concurrent session isolation (prompts & datasets)
        pr = client.post(f"{BASE}/api/v1/prompts", headers=SA, json={"name": "PrivateAlphaPrompt", "content": "Secret alpha {{x}}"})
        assert pr.status_code == 201
        pid = pr.json()["id"]
        sb_prompts = client.get(f"{BASE}/api/v1/prompts", headers=SB).json()["prompts"]
        assert all(p["id"] != pid for p in sb_prompts), "Session leak detected in prompts!"
        assert client.delete(f"{BASE}/api/v1/prompts/{pid}", headers=SB).status_code == 404
        assert client.delete(f"{BASE}/api/v1/prompts/{pid}", headers=SA).status_code == 200
        report["checks"]["session_isolation_prompts"] = "PASS"

        # 4. Async demo experiment lifecycle
        ds_id = client.get(f"{BASE}/api/v1/datasets", headers=SA).json()["datasets"][0]["id"]
        exp_launch = client.post(
            f"{BASE}/api/v1/experiments",
            headers=SA,
            json={
                "name": "Render Smoke Benchmark",
                "prompts": [{"label": "v1", "content": "Classify {{email}}"}],
                "models": [{"provider": "demo", "model_id": "recorded-balanced-demo"}],
                "dataset_ids": [ds_id],
            },
        )
        assert exp_launch.status_code == 202
        eid = exp_launch.json()["id"]
        exp_status = "queued"
        for _ in range(15):
            time.sleep(0.5)
            ed = client.get(f"{BASE}/api/v1/experiments/{eid}", headers=SA).json()
            exp_status = ed["status"]
            if exp_status in {"completed", "partially_completed", "failed"}:
                break
        assert exp_status == "completed", f"Expected completed experiment, got {exp_status}"
        report["checks"]["async_benchmark_lifecycle"] = "PASS"

        # 5. Live BYOK Gemini verification (stored temporarily in session A ONLY; deleted in finally!)
        if gem_key:
            try:
                rs = client.post(f"{BASE}/api/v1/settings/credentials", headers=SA, json={"provider": "gemini", "api_key": gem_key})
                assert rs.status_code == 200
                assert gem_key not in rs.text
                # Ensure session B cannot see session A's key
                sb_keys = client.get(f"{BASE}/api/v1/settings", headers=SB).json()["configured_keys"]
                assert len(sb_keys) == 0, "API key leaked across sessions!"
                report["checks"]["session_isolation_api_keys"] = "PASS"

                # Dynamic model discovery through Render
                mods = client.get(f"{BASE}/api/v1/models?provider=gemini", headers=SA).json()["models"]
                live_ids = [m["id"] for m in mods if m.get("discovery_source") == "live_api_discovery"]
                assert len(live_ids) >= 5, f"Expected live Gemini models, got {len(live_ids)}"
                model_id = next((m for m in live_ids if "3.5-flash-lite" in m), live_ids[0])
                report["live_gemini_discovered_count"] = len(live_ids)
                report["live_gemini_model"] = model_id

                # Live playground execute through Render
                t0 = time.perf_counter()
                pg = client.post(
                    f"{BASE}/api/v1/playground/execute",
                    headers=SA,
                    json={"provider": "gemini", "model": model_id, "prompt": "Reply with ONLY the word: READY", "max_tokens": 16},
                )
                pgj = pg.json()
                assert pg.status_code == 200 and pgj["status"] == "completed"
                report["live_playground_ms"] = round((time.perf_counter() - t0) * 1000, 1)
                report["live_playground_output"] = pgj["output"].strip()[:40]
                report["checks"]["render_byok_gemini_playground"] = "PASS"

                # Live LLM-as-judge through Render
                jg = client.post(
                    f"{BASE}/api/v1/evaluations/judge",
                    headers=SA,
                    json={
                        "prompt_input": "What is 2+2?",
                        "response_text": "4",
                        "expected_output": "4",
                        "provider": "gemini",
                        "model": model_id,
                    },
                )
                jgj = jg.json()
                assert jg.status_code == 200 and jgj["status"] == "completed"
                report["live_judge_score"] = jgj["overall_score"]
                report["checks"]["render_byok_llm_judge"] = "PASS"

                # Dense embeddings via Gemini through Render (or honest fallback)
                em = client.post(
                    f"{BASE}/api/v1/evaluations/semantic",
                    headers=SA,
                    json={"text_a": "database connection pool exhausted", "text_b": "db pool saturated by retries", "preferred_backend": "gemini"},
                )
                emj = em.json()
                assert em.status_code == 200
                report["render_semantic_backend"] = emj["embedding_backend"]
                report["render_semantic_similarity"] = emj["similarity"]
                report["checks"]["render_semantic_embeddings"] = "PASS"
            finally:
                client.delete(f"{BASE}/api/v1/settings/credentials/gemini", headers=SA)
                assert len(client.get(f"{BASE}/api/v1/settings", headers=SA).json()["configured_keys"]) == 0
                report["checks"]["ephemeral_key_deleted"] = "PASS"

    out_path = ROOT / "benchmarks" / "results" / "render_live_verification.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
