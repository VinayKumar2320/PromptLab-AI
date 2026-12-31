"""Fast, genuinely executed live LLM benchmark, LLM-as-judge, dense embedding,
and live prompt optimization experiment (Gemini 3.5 Flash-Lite + Ollama nomic-embed-text).

Uses GEMINI_API_KEY from environment (never printed or committed).
"""

from __future__ import annotations

import asyncio
import json
import os
import platform
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.app.evaluators.embeddings import compute_semantic_similarity  # noqa: E402
from backend.app.evaluators.engine import aggregate_statistics, evaluate_single_case  # noqa: E402
from backend.app.evaluators.llm_judge import evaluate_with_llm_judge  # noqa: E402
from backend.app.optimizers.live_optimizer import run_live_llm_optimization  # noqa: E402
from backend.app.providers.adapters import get_provider  # noqa: E402
from backend.app.providers.base import ProviderRequest  # noqa: E402

EVAL_CASES = [
    {
        "external_id": "EM-01", "split": "dev",
        "input_variables": {"email": "I was charged twice on invoice #4421 for March."},
        "expected_output": "billing",
        "evaluation_criteria": {"evaluators": ["case_insensitive_match"], "pass_threshold": 0.9},
    },
    {
        "external_id": "EM-02", "split": "dev",
        "input_variables": {"email": "API returns HTTP 502 intermittently since we enabled webhooks."},
        "expected_output": "technical_support",
        "evaluation_criteria": {"evaluators": ["case_insensitive_match"], "pass_threshold": 0.9},
    },
    {
        "external_id": "EM-03", "split": "dev",
        "input_variables": {"email": "Someone attempted to log into my admin account from an unknown IP."},
        "expected_output": "security",
        "evaluation_criteria": {"evaluators": ["case_insensitive_match"], "pass_threshold": 0.9},
    },
    {
        "external_id": "EM-04", "split": "test",
        "input_variables": {"email": "Can you send enterprise volume pricing for 500 seats?"},
        "expected_output": "sales",
        "evaluation_criteria": {"evaluators": ["case_insensitive_match"], "pass_threshold": 0.9},
    },
    {
        "external_id": "EM-05", "split": "test",
        "input_variables": {"email": "Need SOC2 report before our security review closes our annual contract renewal."},
        "expected_output": "security",
        "evaluation_criteria": {"evaluators": ["case_insensitive_match"], "pass_threshold": 0.9},
    },
]

JSON_CASES = [
    {
        "external_id": "JSN-01",
        "prompt": "Return ONLY valid JSON with keys service (string), severity (low|medium|high|critical), latency_ms (number) for: api-gateway had high latency of 950ms.",
        "schema": {
            "type": "object",
            "required": ["service", "severity", "latency_ms"],
            "properties": {
                "service": {"type": "string"},
                "severity": {"type": "string", "enum": ["low", "medium", "high", "critical"]},
                "latency_ms": {"type": "number"},
            },
        },
    },
]

NAIVE_BASELINE = "What is this email about? {{email}}"


async def main() -> None:
    gemini_key = os.environ.get("GEMINI_API_KEY")
    if not gemini_key:
        raise SystemExit("GEMINI_API_KEY not set")

    gem = get_provider("gemini")
    discovered = await gem.list_models(api_key=gemini_key)
    preferred = [m.id for m in discovered if "3.5-flash-lite" in m.id]
    if not preferred:
        preferred = [m.id for m in discovered if "flash-lite" in m.id and "image" not in m.id and "audio" not in m.id]
    model_id = preferred[0] if preferred else "gemini-3.5-flash-lite"
    print(f"Using dynamically discovered live model: {model_id} (of {len(discovered)} discovered)", flush=True)

    # 1. Real dense embedding test via local Ollama nomic-embed-text (768-d)
    emb = await compute_semantic_similarity(
        "A retry storm exhausted the database connection pool causing 4.2s latency.",
        "Database pool saturation triggered by cascading retries led to 4.2s API slowdowns.",
        preferred_backend="ollama",
        model="nomic-embed-text",
    )

    # 2. Strict classification benchmark on Gemini
    strict_prompt = (
        "Classify the email into EXACTLY ONE lowercase label from: billing, technical_support, sales, security.\n"
        "Output ONLY the single label with no punctuation or extra text.\n"
        "Email: {{email}}"
    )
    scores, passed, lats = [], [], []
    in_tok, out_tok = 0, 0
    case_rows = []
    for c in EVAL_CASES:
        r = await gem.generate(
            ProviderRequest(
                provider="gemini",
                model=model_id,
                prompt=strict_prompt.replace("{{email}}", c["input_variables"]["email"]),
                temperature=0.0,
                max_tokens=32,
                api_key=gemini_key,
            )
        )
        ev = evaluate_single_case(r.output.strip(), expected_output=c["expected_output"], criteria=c["evaluation_criteria"])
        scores.append(ev["score"])
        passed.append(ev["passed"])
        lats.append(r.latency_ms)
        in_tok += r.input_tokens
        out_tok += r.output_tokens
        case_rows.append({
            "case_id": c["external_id"],
            "expected": c["expected_output"],
            "output": r.output.strip()[:80],
            "passed": ev["passed"],
            "score": ev["score"],
            "latency_ms": r.latency_ms,
            "error": r.error_message,
        })

    # 3. JSON Schema compliance test
    jr = await gem.generate(
        ProviderRequest(
            provider="gemini",
            model=model_id,
            prompt=JSON_CASES[0]["prompt"],
            temperature=0.0,
            max_tokens=128,
            json_schema=JSON_CASES[0]["schema"],
            api_key=gemini_key,
        )
    )
    jev = evaluate_single_case(
        jr.output,
        criteria={"evaluators": ["json_valid", "json_schema"], "json_schema": JSON_CASES[0]["schema"]},
    )

    # 4. Real LLM-as-Judge test
    judge = await evaluate_with_llm_judge(
        prompt_input="Summarize the incident: DB pool exhausted due to retry storm; raised pool to 40.",
        response_text="A retry storm saturated the database connection pool; engineers resolved it by increasing max_pool_size to 40.",
        expected_output="DB pool exhausted by retry storm; fixed by raising pool size to 40.",
        reference_context="API latency spiked due to exhausted DB connection pool from retry storm. Resolved by raising max_pool_size to 40.",
        provider="gemini",
        model=model_id,
        api_key=gemini_key,
    )

    # 5. Genuine live LLM prompt optimization experiment (naive -> optimized)
    print("Running genuine live optimization on Gemini...", flush=True)
    opt = await run_live_llm_optimization(
        baseline_prompt=NAIVE_BASELINE,
        cases=EVAL_CASES,
        provider="gemini",
        model=model_id,
        api_key=gemini_key,
        max_iterations=2,
        max_concurrency=2,
    )

    report = {
        "generated_at": datetime.now(UTC).isoformat(),
        "environment": {
            "platform": platform.platform(),
            "machine": platform.machine(),
            "python": platform.python_version(),
        },
        "gemini_discovered_count": len(discovered),
        "live_model": f"gemini/{model_id}",
        "dense_embeddings_test": emb,
        "classification_benchmark": {
            "stats": aggregate_statistics(scores, passed, lats),
            "input_tokens": in_tok,
            "output_tokens": out_tok,
            "cases": case_rows,
        },
        "json_schema_test": {
            "passed": jev["passed"],
            "score": jev["score"],
            "latency_ms": jr.latency_ms,
            "output": jr.output[:200],
            "evaluators": jev["evaluator_results"],
        },
        "llm_judge_sample": judge,
        "live_optimization": opt,
    }
    out = ROOT / "benchmarks" / "results" / "live_llm_v11.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
