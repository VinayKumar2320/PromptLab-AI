"""Generate a deterministic, balanced 120-case evaluation benchmark dataset
covering 6 task categories (20 cases each) with seeded dev (50%), val (25%),
and held-out test (25%) splits. License: MIT (original synthetic data).
"""

from __future__ import annotations

import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RNG = random.Random(20261231)

EMAIL_SPECS = [
    ("Double charge appeared on March invoice #", "billing"),
    ("Need a W-9 and VAT receipt for payment #", "billing"),
    ("Cancel subscription and confirm prorated refund for acct #", "billing"),
    ("Credit card renewal declined on order #", "billing"),
    ("Billing address change required for PO #", "billing"),
    ("API throws HTTP 502 on webhook endpoint #", "technical_support"),
    ("SSE stream hangs past 4k tokens on cluster #", "technical_support"),
    ("Foreign key constraint error in migration #", "technical_support"),
    ("TLS certificate rotation broke HMAC check on svc #", "technical_support"),
    ("Python SDK timeout under retry storm job #", "technical_support"),
    ("Requesting enterprise quote for 250 seats ref #", "sales"),
    ("Can we schedule an executive product demo ref #", "sales"),
    ("Multi-year volume discount tiers inquiry ref #", "sales"),
    ("Upgrading from Team to Enterprise SLA contract #", "sales"),
    ("Partner reseller pricing terms request ref #", "sales"),
    ("Unauthorized login attempt from unknown IP alert #", "security"),
    ("Suspected API key leak in public repository #", "security"),
    ("Please provide latest SOC 2 Type II report #", "security"),
    ("Suspicious SAML SSO assertion in audit log #", "security"),
    ("Vulnerability disclosure CVE report ticket #", "security"),
]


def main() -> None:
    cases: list[dict] = []

    def assign_splits(items: list[dict]) -> list[dict]:
        idxs = list(range(len(items)))
        RNG.shuffle(idxs)
        for rank, idx in enumerate(idxs):
            if rank < 10:
                items[idx]["split"] = "dev"
            elif rank < 15:
                items[idx]["split"] = "val"
            else:
                items[idx]["split"] = "test"
        return items

    # 1. Email classification (20)
    emails = []
    for i, (tmpl, label) in enumerate(EMAIL_SPECS, start=1):
        emails.append({
            "id": f"EM-{i:03d}",
            "category": "email_classification",
            "input": {"email": f"{tmpl}{1000 + i}."},
            "expected_output": label,
            "criteria": {"evaluators": ["case_insensitive_match"], "pass_threshold": 0.9},
        })
    cases.extend(assign_splits(emails))

    # 2. Structured JSON generation (20)
    severities = ["low", "medium", "high", "critical"]
    jsons = []
    for i in range(1, 21):
        sev = severities[(i - 1) % 4]
        lat = 120 + i * 45
        jsons.append({
            "id": f"JSN-{i:03d}",
            "category": "json_generation",
            "input": {"text": f"Emit alert JSON for service svc-{i}, severity {sev}, latency_ms {lat}."},
            "expected_output": json.dumps({"service": f"svc-{i}", "severity": sev, "latency_ms": lat}),
            "criteria": {
                "evaluators": ["json_valid", "json_schema"],
                "json_schema": {
                    "type": "object",
                    "required": ["service", "severity", "latency_ms"],
                    "properties": {
                        "service": {"type": "string"},
                        "severity": {"type": "string", "enum": severities},
                        "latency_ms": {"type": "number"},
                    },
                },
                "pass_threshold": 0.9,
            },
        })
    cases.extend(assign_splits(jsons))

    # 3. Instruction adherence (20)
    insts = []
    for i in range(1, 21):
        forbidden = "magic" if i % 2 == 0 else "secret"
        insts.append({
            "id": f"INS-{i:03d}",
            "category": "instruction_adherence",
            "input": {"task": f"Explain concept #{i} (idempotency) in 5-25 words without using '{forbidden}'."},
            "expected_output": "Idempotency guarantees repeated identical requests yield the exact same system state as a single request.",
            "criteria": {"evaluators": ["keywords", "length_compliance"], "must_include": ["same"], "must_exclude": [forbidden], "min_words": 5, "max_words": 25, "pass_threshold": 0.9},
        })
    cases.extend(assign_splits(insts))

    # 4. Information extraction (20)
    cities = ["Seattle", "New York", "Austin", "Boston", "Chicago"]
    exts = []
    for i in range(1, 21):
        city = cities[(i - 1) % len(cities)]
        exts.append({
            "id": f"EXT-{i:03d}",
            "category": "information_extraction",
            "input": {"text": f"Engineer_{i} joined Acme_{i} as Lead in {city}."},
            "expected_output": json.dumps({"name": f"Engineer_{i}", "company": f"Acme_{i}", "location": city}),
            "criteria": {"evaluators": ["json_valid", "required_fields"], "required_fields": ["name", "company", "location"], "pass_threshold": 0.9},
        })
    cases.extend(assign_splits(exts))

    # 5. Summarization (20)
    sums = []
    for i in range(1, 21):
        pool = 20 + i * 2
        sums.append({
            "id": f"SUM-{i:03d}",
            "category": "summarization",
            "input": {"document": f"Incident {i}: retry storm exhausted DB connection pool causing latency spike. Engineers raised max_pool_size to {pool} and enabled backoff."},
            "expected_output": f"Retry storm exhausted DB pool; resolved by raising pool size to {pool} and adding backoff.",
            "criteria": {"evaluators": ["keywords", "length_compliance"], "must_include": [str(pool)], "min_words": 6, "max_words": 35, "pass_threshold": 0.8},
        })
    cases.extend(assign_splits(sums))

    # 6. Ambiguous / missing-context abstention (20)
    ambs = []
    for i in range(1, 21):
        ambs.append({
            "id": f"AMB-{i:03d}",
            "category": "ambiguous_handling",
            "input": {"context": f"Release note #{i}: added WAL mode and retry limits.", "question": f"What was Q{(i % 4) + 1} revenue margin?"},
            "expected_output": "INSUFFICIENT_CONTEXT",
            "criteria": {"evaluators": ["substring"], "substring": "INSUFFICIENT_CONTEXT", "pass_threshold": 0.9},
        })
    cases.extend(assign_splits(ambs))

    out_dir = ROOT / "datasets"
    out_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "name": "PromptLab AI Balanced 120-Case Benchmark Suite",
        "version": "1.3.0",
        "license": "MIT",
        "seed": 20261231,
        "total_cases": len(cases),
        "split_counts": {
            "dev": sum(1 for c in cases if c["split"] == "dev"),
            "val": sum(1 for c in cases if c["split"] == "val"),
            "test": sum(1 for c in cases if c["split"] == "test"),
        },
        "cases": cases,
    }
    target = out_dir / "benchmark_120.json"
    target.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"Generated {target} ({payload['total_cases']} cases, splits={payload['split_counts']})")


if __name__ == "__main__":
    main()
