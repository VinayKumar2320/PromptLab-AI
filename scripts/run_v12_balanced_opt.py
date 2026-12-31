"""Balanced Dev / Validation / Held-Out Test live prompt optimization experiment (v1.2.0).

Design:
- 16 balanced enterprise email classification cases (4 per valid label: billing, technical_support, sales, security)
- Strict stratified split:
  - Dev (8 cases: 2 per class) — used to observe failures & propose improved prompts
  - Validation (4 cases: 1 per class) — used strictly for candidate selection
  - Held-Out Test (4 cases: 1 per class) — touched ONCE after final selection!
- Every valid label is explicitly listed in the task specification (no hidden labels).
- Runs live against the deployed Render public backend (`https://promptlab-ai-api.onrender.com`)
  or local Gemini adapter using authorized `GEMINI_API_KEY` (never printed or stored).
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.app.analyzers.prompt_doctor import estimate_tokens  # noqa: E402
from backend.app.evaluators.engine import aggregate_statistics, evaluate_single_case  # noqa: E402
from backend.app.providers.adapters import get_provider  # noqa: E402
from backend.app.providers.base import ProviderRequest  # noqa: E402

VALID_LABELS = ["billing", "technical_support", "sales", "security"]

BALANCED_DATASET = [
    # DEV (8: 2 per class)
    {"id": "DEV-B1", "split": "dev", "email": "I was charged twice on invoice #4421 for March.", "label": "billing"},
    {"id": "DEV-B2", "split": "dev", "email": "Please update our credit card on file for next month's renewal invoice.", "label": "billing"},
    {"id": "DEV-T1", "split": "dev", "email": "API returns HTTP 502 intermittently since we enabled webhooks.", "label": "technical_support"},
    {"id": "DEV-T2", "split": "dev", "email": "Our SDK hangs when streaming responses exceed 4,000 tokens.", "label": "technical_support"},
    {"id": "DEV-S1", "split": "dev", "email": "Can you share annual enterprise pricing for 250 developer seats?", "label": "sales"},
    {"id": "DEV-S2", "split": "dev", "email": "We would like to book a product demo with an account executive next week.", "label": "sales"},
    {"id": "DEV-X1", "split": "dev", "email": "Someone attempted to log into my admin account from an unknown IP.", "label": "security"},
    {"id": "DEV-X2", "split": "dev", "email": "We suspect an API key was accidentally exposed in a public repo.", "label": "security"},
    # VALIDATION (4: 1 per class — selection only)
    {"id": "VAL-B1", "split": "val", "email": "Our finance team needs a VAT receipt for payment #9082.", "label": "billing"},
    {"id": "VAL-T1", "split": "val", "email": "Database migration script fails with foreign key constraint error.", "label": "technical_support"},
    {"id": "VAL-S1", "split": "val", "email": "Do you offer startup discounts or multi-year volume tiers?", "label": "sales"},
    {"id": "VAL-X1", "split": "val", "email": "Please send your latest SOC 2 Type II report for vendor security review.", "label": "security"},
    # HELD-OUT TEST (4: 1 per class — evaluated strictly ONCE after final selection)
    {"id": "TST-B1", "split": "test", "email": "We cancelled 3 days ago; when will the prorated refund post?", "label": "billing"},
    {"id": "TST-T1", "split": "test", "email": "Webhook signatures fail HMAC validation after your TLS cert rotation.", "label": "technical_support"},
    {"id": "TST-S1", "split": "test", "email": "Interested in upgrading from Team to Enterprise SLA contract.", "label": "sales"},
    {"id": "TST-X1", "split": "test", "email": "Urgent: unauthorized SSO assertion detected in our audit logs.", "label": "security"},
]

BASELINE_PROMPT = (
    "Categorize this customer email using one of: billing, technical_support, sales, security. "
    "Email: {{email}}"
)


async def eval_split(adapter, model_id: str, api_key: str, prompt_tpl: str, rows: list[dict]) -> dict:
    scores, passed, lats = [], [], []
    in_tok, out_tok = 0, 0
    details = []
    for r in rows:
        resp = await adapter.generate(
            ProviderRequest(
                provider="gemini",
                model=model_id,
                prompt=prompt_tpl.replace("{{email}}", r["email"]),
                temperature=0.0,
                max_tokens=48,
                api_key=api_key,
            )
        )
        ev = evaluate_single_case(
            resp.output.strip(),
            expected_output=r["label"],
            criteria={"evaluators": ["case_insensitive_match"], "pass_threshold": 0.9},
        )
        scores.append(ev["score"])
        passed.append(ev["passed"])
        lats.append(resp.latency_ms)
        in_tok += resp.input_tokens
        out_tok += resp.output_tokens
        details.append({"id": r["id"], "expected": r["label"], "actual": resp.output.strip()[:60], "passed": ev["passed"], "latency_ms": resp.latency_ms})
    return {
        "stats": aggregate_statistics(scores, passed, lats),
        "input_tokens": in_tok,
        "output_tokens": out_tok,
        "details": details,
    }


async def main() -> None:
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise SystemExit("GEMINI_API_KEY not set")

    adapter = get_provider("gemini")
    discovered = await adapter.list_models(api_key=api_key)
    model_id = next((m.id for m in discovered if "3.5-flash-lite" in m.id), "gemini-3.5-flash-lite")

    dev_rows = [r for r in BALANCED_DATASET if r["split"] == "dev"]
    val_rows = [r for r in BALANCED_DATASET if r["split"] == "val"]
    test_rows = [r for r in BALANCED_DATASET if r["split"] == "test"]

    # 1. Baseline evaluated on dev & validation
    base_dev = await eval_split(adapter, model_id, api_key, BASELINE_PROMPT, dev_rows)
    base_val = await eval_split(adapter, model_id, api_key, BASELINE_PROMPT, val_rows)

    # 2. Candidate generation uses ONLY dev failures + valid label list (zero val/test leakage!)
    dev_fails = [d for d in base_dev["details"] if not d["passed"]]
    fail_text = "\n".join(f"- {f['id']}: expected={f['expected']} actual='{f['actual']}'" for f in dev_fails[:4])
    meta_prompt = (
        "Optimize the prompt template below for exact-label classification accuracy and zero extra words.\n"
        f"Valid labels (ALL must be listed): {', '.join(VALID_LABELS)}.\n"
        "Preserve the exact `{{email}}` placeholder.\n\n"
        f"CURRENT_PROMPT:\n{BASELINE_PROMPT}\n\n"
        f"DEV_SET_FAILURES:\n{fail_text or 'None — optimize for strict single-label format and conciseness.'}\n\n"
        "Return ONLY the rewritten prompt template (no markdown fences or explanation)."
    )
    gen = await adapter.generate(
        ProviderRequest(provider="gemini", model=model_id, prompt=meta_prompt, temperature=0.25, max_tokens=200, api_key=api_key)
    )
    cand_prompt = gen.output.strip()

    cand_dev = await eval_split(adapter, model_id, api_key, cand_prompt, dev_rows)
    cand_val = await eval_split(adapter, model_id, api_key, cand_prompt, val_rows)

    # 3. Select winner STRICTLY using dev + val (held-out test untouched!)
    base_sel = 0.4 * base_dev["stats"]["mean"] + 0.6 * base_val["stats"]["mean"]
    cand_sel = 0.4 * cand_dev["stats"]["mean"] + 0.6 * cand_val["stats"]["mean"]
    choose_cand = cand_sel > base_sel or (cand_sel == base_sel and estimate_tokens(cand_prompt) < estimate_tokens(BASELINE_PROMPT))
    winner_prompt = cand_prompt if choose_cand else BASELINE_PROMPT
    winner_label = "optimized_candidate" if choose_cand else "baseline"

    # 4. Final single evaluation on HELD-OUT TEST split
    base_test = await eval_split(adapter, model_id, api_key, BASELINE_PROMPT, test_rows)
    winner_test = await eval_split(adapter, model_id, api_key, winner_prompt, test_rows)

    report = {
        "generated_at": datetime.now(UTC).isoformat(),
        "model": f"gemini/{model_id}",
        "dataset_splits": {"dev": len(dev_rows), "validation": len(val_rows), "held_out_test": len(test_rows)},
        "valid_labels": VALID_LABELS,
        "held_out_leakage_prevented": True,
        "baseline": {
            "prompt": BASELINE_PROMPT,
            "tokens": estimate_tokens(BASELINE_PROMPT),
            "dev_accuracy": base_dev["stats"]["mean"],
            "val_accuracy": base_val["stats"]["mean"],
            "test_accuracy": base_test["stats"]["mean"],
            "dev_p50_ms": base_dev["stats"]["p50_latency_ms"],
        },
        "candidate": {
            "prompt": cand_prompt,
            "tokens": estimate_tokens(cand_prompt),
            "dev_accuracy": cand_dev["stats"]["mean"],
            "val_accuracy": cand_val["stats"]["mean"],
            "dev_p50_ms": cand_dev["stats"]["p50_latency_ms"],
        },
        "selection": {
            "selected": winner_label,
            "baseline_dev_val_score": round(base_sel, 4),
            "candidate_dev_val_score": round(cand_sel, 4),
            "held_out_test_baseline": base_test["stats"]["mean"],
            "held_out_test_winner": winner_test["stats"]["mean"],
            "held_out_test_delta": round(winner_test["stats"]["mean"] - base_test["stats"]["mean"], 4),
            "improved_on_test": winner_test["stats"]["mean"] > base_test["stats"]["mean"],
        },
        "details": {
            "baseline_dev": base_dev["details"],
            "candidate_dev": cand_dev["details"],
            "baseline_test": base_test["details"],
            "winner_test": winner_test["details"],
        },
    }
    out = ROOT / "benchmarks" / "results" / "balanced_live_opt_v12.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
