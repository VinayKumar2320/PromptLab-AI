"""PromptLab AI v1.3.0 live multi-model benchmark verifying the reasoning-model
token-budget headroom fix (min 256 tokens + adaptive retry on truncation +
explicit empty/truncated/error/timeout tracking).

Runs live against authorized free-tier/local providers ONLY:
- Dynamically discovered `gemini/gemini-3.5-flash-lite` (if GEMINI_API_KEY set)
- Local Ollama `qwen3:8b` with `disable_thinking=True` (zero paid API cost)

Measures a balanced 12-case subset (from datasets/benchmark_120.json, all 4 labels
represented across dev/val/test) to stay strictly inside free-tier RPM/quota limits!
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

from backend.app.evaluators.engine import (  # noqa: E402
    aggregate_statistics,
    compute_classification_metrics,
    evaluate_single_case,
)
from backend.app.providers.adapters import get_provider  # noqa: E402
from backend.app.providers.base import ProviderRequest  # noqa: E402

CLASS_PROMPT = (
    "Classify the customer email into EXACTLY ONE lowercase label from: "
    "billing, technical_support, sales, security.\n"
    "Output ONLY the label with no punctuation or extra words.\n"
    "Email: {{email}}"
)


async def run_provider_bench(provider: str, model: str, cases: list[dict], api_key: str | None = None, disable_thinking: bool = False) -> dict:
    adapter = get_provider(provider)
    scores, passed, lats = [], [], []
    preds, labels = [], []
    in_tok = out_tok = reason_tok = retries = 0
    empty_cnt = trunc_cnt = err_cnt = 0
    rows = []

    for c in cases:
        prompt = CLASS_PROMPT.replace("{{email}}", c["input"]["email"])
        resp = await adapter.generate(
            ProviderRequest(
                provider=provider,
                model=model,
                prompt=prompt,
                temperature=0.0,
                max_tokens=48,  # Intentionally small — verifies reasoning headroom bumps it to >=256!
                timeout_seconds=45.0,
                api_key=api_key,
                adaptive_retry_on_truncation=True,
                disable_thinking=disable_thinking,
            )
        )
        in_tok += resp.input_tokens
        out_tok += resp.output_tokens
        reason_tok += resp.reasoning_tokens
        retries += resp.retry_count
        if resp.status == "error":
            err_cnt += 1
        if resp.failure_category == "empty_response":
            empty_cnt += 1
        if resp.failure_category == "truncated":
            trunc_cnt += 1

        ev = evaluate_single_case(resp.output, expected_output=c["expected_output"], criteria=c["criteria"])
        scores.append(ev["score"])
        passed.append(ev["passed"])
        lats.append(resp.latency_ms)
        preds.append(resp.output)
        labels.append(c["expected_output"])
        rows.append({
            "id": c["id"],
            "split": c["split"],
            "expected": c["expected_output"],
            "actual": resp.output[:60],
            "passed": ev["passed"],
            "token_budget_used": resp.token_budget_used,
            "finish_reason": resp.finish_reason,
            "failure_category": resp.failure_category,
            "reasoning_tokens": resp.reasoning_tokens,
            "retry_count": resp.retry_count,
            "latency_ms": resp.latency_ms,
        })

    n = len(cases)
    stats = aggregate_statistics(scores, passed, lats)
    clf = compute_classification_metrics(preds, labels)
    return {
        "provider": provider,
        "model": model,
        "sample_size": n,
        "disable_thinking": disable_thinking,
        "accuracy": clf["accuracy"],
        "macro_precision": clf["macro_precision"],
        "macro_recall": clf["macro_recall"],
        "macro_f1": clf["macro_f1"],
        "p50_latency_ms": stats["p50_latency_ms"],
        "p95_latency_ms": stats["p95_latency_ms"],
        "input_tokens": in_tok,
        "output_tokens": out_tok,
        "reasoning_tokens": reason_tok,
        "empty_response_rate": round(empty_cnt / n, 4),
        "truncation_rate": round(trunc_cnt / n, 4),
        "provider_error_rate": round(err_cnt / n, 4),
        "retry_rate": round(retries / n, 4),
        "estimated_cost_usd": 0.0,
        "cases": rows,
    }


async def main() -> None:
    ds = json.loads((ROOT / "datasets" / "benchmark_120.json").read_text(encoding="utf-8"))
    email_cases = [c for c in ds["cases"] if c["category"] == "email_classification"]
    # Pick 12 balanced cases (3 per class) keeping exact split markers
    chosen: list[dict] = []
    counts: dict[str, int] = {}
    for c in email_cases:
        lbl = c["expected_output"]
        if counts.get(lbl, 0) < 3:
            chosen.append(c)
            counts[lbl] = counts.get(lbl, 0) + 1

    results = []
    gemini_key = os.environ.get("GEMINI_API_KEY")
    if gemini_key:
        gem = get_provider("gemini")
        discovered = await gem.list_models(api_key=gemini_key)
        model_id = next((m.id for m in discovered if "3.5-flash-lite" in m.id), "gemini-3.5-flash-lite")
        print(f"Benchmarking Gemini ({model_id}) on {len(chosen)} balanced cases with req max_tokens=48 (auto-headroom >=256)...", flush=True)
        results.append(await run_provider_bench("gemini", model_id, chosen, api_key=gemini_key))

    print(f"Benchmarking local Ollama (qwen3:8b, disable_thinking=True) on {len(chosen)} balanced cases...", flush=True)
    results.append(await run_provider_bench("ollama", "qwen3:8b", chosen, disable_thinking=True))

    report = {
        "generated_at": datetime.now(UTC).isoformat(),
        "version": "1.3.0",
        "environment": {
            "platform": platform.platform(),
            "machine": platform.machine(),
            "python": platform.python_version(),
        },
        "dataset": "datasets/benchmark_120.json (balanced 12-case email classification slice, 3 per label)",
        "unconfigured_providers": ["groq", "openrouter", "openai", "anthropic", "xai"],
        "limitations": (
            "12-case free-tier slice chosen to avoid RPM throttling. "
            "Groq and OpenRouter API keys are not configured in this environment and were not fabricated."
        ),
        "results": results,
    }
    out = ROOT / "benchmarks" / "results" / "v13_multimodel_bench.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
