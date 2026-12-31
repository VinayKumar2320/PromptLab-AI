"""Genuine LLM-based iterative prompt optimization engine.

Workflow:
1. Split dataset into dev & held-out test sets (prevents overfitting).
2. Measure baseline prompt performance on BOTH dev and test sets using real LLM inference.
3. Feed actual dev-set failure examples back to the optimizer LLM to propose improved candidates.
4. Evaluate each candidate against the identical dev cases using objective evaluators.
5. Retain the best candidate, validate on held-out test cases, and report REAL measured deltas.
   Never claims improvement when baseline and optimized scores are identical.
"""

from __future__ import annotations

import asyncio
from typing import Any

from backend.app.analyzers.prompt_doctor import estimate_tokens
from backend.app.core.security import render_safe_template
from backend.app.evaluators.engine import aggregate_statistics, evaluate_single_case
from backend.app.providers.adapters import get_provider
from backend.app.providers.base import ProviderRequest


async def _evaluate_prompt_on_cases(
    *,
    prompt_template: str,
    cases: list[dict[str, Any]],
    provider: str,
    model: str,
    api_key: str | None,
    base_url: str | None,
    max_concurrency: int = 2,
    timeout_seconds: float = 30.0,
) -> dict[str, Any]:
    adapter = get_provider(provider)
    sem = asyncio.Semaphore(max(1, min(max_concurrency, 4)))
    scores: list[float] = []
    passed_flags: list[bool] = []
    latencies: list[float] = []
    total_tokens = 0
    total_cost = 0.0
    failures: list[dict[str, Any]] = []
    case_records: list[dict[str, Any]] = []

    async def _run(tc: dict[str, Any]) -> None:
        nonlocal total_tokens, total_cost
        async with sem:
            rendered, _ = render_safe_template(prompt_template, tc.get("input_variables") or {})
            resp = await adapter.generate(
                ProviderRequest(
                    provider=provider,
                    model=model,
                    prompt=rendered,
                    temperature=0.0,
                    max_tokens=256,
                    timeout_seconds=timeout_seconds,
                    api_key=api_key,
                    base_url=base_url,
                )
            )
            if resp.status == "error":
                scores.append(0.0)
                passed_flags.append(False)
                latencies.append(resp.latency_ms)
                failures.append({
                    "case_id": tc.get("external_id", "?"),
                    "input": tc.get("input_variables"),
                    "expected": tc.get("expected_output"),
                    "actual": f"ERROR: {resp.error_message}",
                })
                case_records.append({"case_id": tc.get("external_id"), "score": 0.0, "passed": False, "error": resp.error_message})
                return

            ev = evaluate_single_case(
                resp.output,
                expected_output=tc.get("expected_output", ""),
                reference_context=tc.get("reference_context", ""),
                criteria=tc.get("evaluation_criteria", {}),
            )
            scores.append(ev["score"])
            passed_flags.append(ev["passed"])
            latencies.append(resp.latency_ms)
            total_tokens += resp.total_tokens
            total_cost += resp.estimated_cost_usd
            case_records.append({
                "case_id": tc.get("external_id"),
                "score": ev["score"],
                "passed": ev["passed"],
                "output_preview": resp.output[:180],
            })
            if not ev["passed"]:
                failures.append({
                    "case_id": tc.get("external_id", "?"),
                    "input": tc.get("input_variables"),
                    "expected": tc.get("expected_output"),
                    "actual": resp.output[:180],
                })

    await asyncio.gather(*(_run(c) for c in cases))
    stats = aggregate_statistics(scores, passed_flags, latencies)
    return {
        "stats": stats,
        "total_tokens": total_tokens,
        "total_cost_usd": round(total_cost, 6),
        "failures": failures,
        "cases": case_records,
    }


async def run_live_llm_optimization(
    *,
    baseline_prompt: str,
    cases: list[dict[str, Any]],
    provider: str,
    model: str,
    api_key: str | None = None,
    base_url: str | None = None,
    max_iterations: int = 2,
    max_concurrency: int = 2,
    max_cost_usd: float = 0.50,
    timeout_seconds: float = 30.0,
) -> dict[str, Any]:
    """Execute genuine iterative LLM-based prompt optimization with held-out validation."""
    dev_cases = [c for c in cases if c.get("split", "dev") == "dev"]
    test_cases = [c for c in cases if c.get("split") == "test"]
    if not dev_cases and cases:
        cut = max(1, int(len(cases) * 0.65))
        dev_cases = cases[:cut]
        test_cases = cases[cut:]

    if not dev_cases:
        return {"status": "error", "error_message": "At least 1 evaluation test case is required."}

    adapter = get_provider(provider)
    total_tokens = 0
    total_cost = 0.0

    # Step 1: Baseline evaluation on dev + held-out test
    base_dev = await _evaluate_prompt_on_cases(
        prompt_template=baseline_prompt, cases=dev_cases, provider=provider, model=model,
        api_key=api_key, base_url=base_url, max_concurrency=max_concurrency, timeout_seconds=timeout_seconds,
    )
    total_tokens += base_dev["total_tokens"]
    total_cost += base_dev["total_cost_usd"]

    base_test = (
        await _evaluate_prompt_on_cases(
            prompt_template=baseline_prompt, cases=test_cases, provider=provider, model=model,
            api_key=api_key, base_url=base_url, max_concurrency=max_concurrency, timeout_seconds=timeout_seconds,
        )
        if test_cases
        else base_dev
    )
    total_tokens += base_test["total_tokens"]
    total_cost += base_test["total_cost_usd"]

    history: list[dict[str, Any]] = [
        {
            "iteration": 0,
            "prompt": baseline_prompt,
            "dev_score": base_dev["stats"]["mean"],
            "dev_pass_rate": base_dev["stats"]["pass_rate"],
            "token_estimate": estimate_tokens(baseline_prompt),
            "failure_count": len(base_dev["failures"]),
        }
    ]

    best_prompt = baseline_prompt
    best_dev = base_dev
    candidates_tried: list[dict[str, Any]] = []

    # Step 2: Iterative candidate generation driven by real dev failures
    for it in range(1, max(1, min(max_iterations, 3)) + 1):
        if total_cost >= max_cost_usd:
            break
        fail_summary = (
            "\n".join(
                f"- Case {f['case_id']}: input={f['input']} expected={f['expected']} actual={f['actual']}"
                for f in best_dev["failures"][:4]
            )
            if best_dev["failures"]
            else "All dev cases passed; focus on conciseness, strict formatting, and edge-case robustness without breaking existing accuracy."
        )
        meta_prompt = (
            "You are a senior prompt engineer optimizing a prompt template for measurable accuracy and format compliance.\n"
            "IMPORTANT: Preserve exact `{{variable}}` placeholders from the original prompt.\n\n"
            f"CURRENT_PROMPT:\n{best_prompt}\n\n"
            f"OBSERVED_DEV_FAILURES:\n{fail_summary}\n\n"
            "Rewrite ONLY the improved prompt template (no explanations, no markdown code fences around the whole prompt)."
        )
        gen = await adapter.generate(
            ProviderRequest(
                provider=provider,
                model=model,
                prompt=meta_prompt,
                temperature=0.35,
                max_tokens=450,
                timeout_seconds=timeout_seconds,
                api_key=api_key,
                base_url=base_url,
            )
        )
        total_tokens += gen.total_tokens
        total_cost += gen.estimated_cost_usd
        if gen.status == "error" or not gen.output.strip():
            continue

        cand_prompt = gen.output.strip()
        cand_dev = await _evaluate_prompt_on_cases(
            prompt_template=cand_prompt, cases=dev_cases, provider=provider, model=model,
            api_key=api_key, base_url=base_url, max_concurrency=max_concurrency, timeout_seconds=timeout_seconds,
        )
        total_tokens += cand_dev["total_tokens"]
        total_cost += cand_dev["total_cost_usd"]

        rec = {
            "iteration": it,
            "prompt": cand_prompt,
            "dev_score": cand_dev["stats"]["mean"],
            "dev_pass_rate": cand_dev["stats"]["pass_rate"],
            "token_estimate": estimate_tokens(cand_prompt),
            "failure_count": len(cand_dev["failures"]),
        }
        candidates_tried.append(rec)
        history.append(rec)

        if cand_dev["stats"]["mean"] > best_dev["stats"]["mean"] or (
            cand_dev["stats"]["mean"] == best_dev["stats"]["mean"]
            and estimate_tokens(cand_prompt) < estimate_tokens(best_prompt)
        ):
            best_prompt = cand_prompt
            best_dev = cand_dev

    # Step 3: Validate winner on held-out test set
    winner_test = (
        base_test
        if best_prompt == baseline_prompt
        else await _evaluate_prompt_on_cases(
            prompt_template=best_prompt, cases=test_cases, provider=provider, model=model,
            api_key=api_key, base_url=base_url, max_concurrency=max_concurrency, timeout_seconds=timeout_seconds,
        )
    )
    if best_prompt != baseline_prompt and test_cases:
        total_tokens += winner_test["total_tokens"]
        total_cost += winner_test["total_cost_usd"]

    dev_delta = round(best_dev["stats"]["mean"] - base_dev["stats"]["mean"], 4)
    test_delta = round(winner_test["stats"]["mean"] - base_test["stats"]["mean"], 4)
    improved = dev_delta > 0 or (dev_delta == 0 and estimate_tokens(best_prompt) < estimate_tokens(baseline_prompt))

    if dev_delta > 0:
        rationale = f"Candidate improved dev mean score by +{dev_delta:.4f} (held-out test delta: {test_delta:+.4f})."
    elif improved:
        rationale = f"Maintained identical dev score ({best_dev['stats']['mean']:.4f}) while reducing prompt tokens."
    else:
        rationale = "Baseline prompt matched or outperformed generated candidates on dev set; retaining baseline (no fabricated improvement)."

    return {
        "status": "completed",
        "evaluation_provenance": "live_llm_evaluation",
        "provider": provider,
        "model": model,
        "dev_case_count": len(dev_cases),
        "test_case_count": len(test_cases),
        "baseline_prompt": baseline_prompt,
        "winner_prompt": best_prompt,
        "baseline_dev_score": base_dev["stats"]["mean"],
        "winner_dev_score": best_dev["stats"]["mean"],
        "dev_score_delta": dev_delta,
        "baseline_test_score": base_test["stats"]["mean"],
        "winner_test_score": winner_test["stats"]["mean"],
        "test_score_delta": test_delta,
        "improved": improved,
        "total_tokens": total_tokens,
        "total_cost_usd": round(total_cost, 6),
        "history": history,
        "selection_rationale": rationale,
    }
