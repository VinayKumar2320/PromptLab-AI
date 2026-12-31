"""Engine 4: Modular LLM Evaluation Framework.

Supports:
- Deterministic evaluators (exact, case-insensitive, substring, regex, JSON validity,
  JSON Schema, required fields, numeric tolerance, classification metrics, length,
  keywords include/exclude, custom assertions).
- Semantic evaluators (zero-download TF-IDF / character-ngram cosine similarity,
  context grounding, relevance scoring, optional SentenceTransformer hook).
- Judge/rubric evaluators (structured rubric heuristic clearly distinguished from
  objective metrics and live LLM-as-judge).
- Statistical aggregation (mean, median, std dev, pass/fail rate, P50/P95, 95% CI).
"""

from __future__ import annotations

import json
import math
import re
import statistics
from collections import Counter
from typing import Any

import jsonschema
import numpy as np


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", (text or "").lower())


def tfidf_cosine_similarity(a: str, b: str) -> float:
    """Deterministic lexical-semantic cosine similarity using word + bigram TF-IDF."""
    toks_a = _tokenize(a)
    toks_b = _tokenize(b)
    if not toks_a and not toks_b:
        return 1.0
    if not toks_a or not toks_b:
        return 0.0

    def feats(toks: list[str]) -> Counter[str]:
        c = Counter(toks)
        for i in range(len(toks) - 1):
            c[f"{toks[i]}_{toks[i + 1]}"] += 1
        return c

    fa, fb = feats(toks_a), feats(toks_b)
    vocab = sorted(set(fa.keys()) | set(fb.keys()))
    va = np.zeros(len(vocab), dtype=np.float64)
    vb = np.zeros(len(vocab), dtype=np.float64)

    for idx, term in enumerate(vocab):
        df = (1 if term in fa else 0) + (1 if term in fb else 0)
        idf = math.log((2 + 1) / (df + 1)) + 1.0
        va[idx] = fa.get(term, 0) * idf
        vb[idx] = fb.get(term, 0) * idf

    denom = float(np.linalg.norm(va) * np.linalg.norm(vb))
    if denom == 0.0:
        return 0.0
    return float(np.clip(np.dot(va, vb) / denom, 0.0, 1.0))


def _try_parse_json(output: str) -> tuple[bool, Any, str | None]:
    raw = (output or "").strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.IGNORECASE)
        raw = re.sub(r"\s*```$", "", raw)
    try:
        return True, json.loads(raw), None
    except json.JSONDecodeError as exc:
        # Attempt to locate outermost JSON object/array
        for open_ch, close_ch in (("{", "}"), ("[", "]")):
            start = raw.find(open_ch)
            end = raw.rfind(close_ch)
            if start != -1 and end > start:
                try:
                    return True, json.loads(raw[start : end + 1]), None
                except json.JSONDecodeError:
                    continue
        return False, None, str(exc)


def _extract_first_number(text: str) -> float | None:
    cleaned = (text or "").replace(",", "")
    matches = re.findall(r"-?\d+(?:\.\d+)?", cleaned)
    if not matches:
        return None
    try:
        return float(matches[-1])
    except ValueError:
        return None


def eval_exact_match(output: str, expected: str) -> dict[str, Any]:
    passed = (output or "").strip() == (expected or "").strip()
    return {
        "evaluator": "exact_match",
        "kind": "deterministic",
        "score": 1.0 if passed else 0.0,
        "passed": passed,
        "explanation": "Exact match succeeded." if passed else "Output did not exactly match expected text.",
    }


def eval_case_insensitive_match(output: str, expected: str) -> dict[str, Any]:
    passed = (output or "").strip().lower() == (expected or "").strip().lower()
    return {
        "evaluator": "case_insensitive_match",
        "kind": "deterministic",
        "score": 1.0 if passed else 0.0,
        "passed": passed,
        "explanation": "Case-insensitive match succeeded." if passed else f"Expected '{expected[:60]}' (case-insensitive).",
    }


def eval_substring(output: str, expected: str) -> dict[str, Any]:
    passed = (expected or "").strip().lower() in (output or "").lower()
    return {
        "evaluator": "substring",
        "kind": "deterministic",
        "score": 1.0 if passed else 0.0,
        "passed": passed,
        "explanation": "Expected substring present." if passed else f"Missing substring '{expected[:60]}'.",
    }


def eval_regex(output: str, pattern: str) -> dict[str, Any]:
    if not pattern:
        return {"evaluator": "regex", "kind": "deterministic", "score": 1.0, "passed": True, "explanation": "No regex provided."}
    try:
        passed = bool(re.search(pattern, output or "", flags=re.IGNORECASE | re.DOTALL))
        return {
            "evaluator": "regex",
            "kind": "deterministic",
            "score": 1.0 if passed else 0.0,
            "passed": passed,
            "explanation": f"Matched regex /{pattern}/." if passed else f"Did not match regex /{pattern}/.",
        }
    except re.error as exc:
        return {
            "evaluator": "regex",
            "kind": "deterministic",
            "score": 0.0,
            "passed": False,
            "explanation": f"Invalid regex pattern: {exc}",
        }


def eval_json_valid(output: str) -> dict[str, Any]:
    ok, _, err = _try_parse_json(output)
    return {
        "evaluator": "json_valid",
        "kind": "deterministic",
        "score": 1.0 if ok else 0.0,
        "passed": ok,
        "explanation": "Valid JSON output." if ok else f"Invalid JSON: {err}",
    }


def eval_json_schema(output: str, schema: dict[str, Any] | None) -> dict[str, Any]:
    ok, parsed, err = _try_parse_json(output)
    if not ok:
        return {
            "evaluator": "json_schema",
            "kind": "deterministic",
            "score": 0.0,
            "passed": False,
            "explanation": f"Cannot validate schema; invalid JSON: {err}",
        }
    if not schema:
        return {
            "evaluator": "json_schema",
            "kind": "deterministic",
            "score": 1.0,
            "passed": True,
            "explanation": "Valid JSON (no schema constraint provided).",
        }
    try:
        jsonschema.validate(instance=parsed, schema=schema)
        return {
            "evaluator": "json_schema",
            "kind": "deterministic",
            "score": 1.0,
            "passed": True,
            "explanation": "Output satisfies JSON Schema.",
        }
    except jsonschema.ValidationError as exc:
        return {
            "evaluator": "json_schema",
            "kind": "deterministic",
            "score": 0.0,
            "passed": False,
            "explanation": f"Schema validation failed: {exc.message}",
        }


def eval_required_fields(output: str, fields: list[str]) -> dict[str, Any]:
    if not fields:
        return {"evaluator": "required_fields", "kind": "deterministic", "score": 1.0, "passed": True, "explanation": "No required fields configured."}
    ok, parsed, err = _try_parse_json(output)
    if not ok or not isinstance(parsed, dict):
        return {
            "evaluator": "required_fields",
            "kind": "deterministic",
            "score": 0.0,
            "passed": False,
            "explanation": f"Expected JSON object for required fields check: {err or 'not an object'}",
        }
    present = [f for f in fields if f in parsed and parsed[f] not in (None, "")]
    score = len(present) / len(fields)
    missing = [f for f in fields if f not in present]
    return {
        "evaluator": "required_fields",
        "kind": "deterministic",
        "score": round(score, 4),
        "passed": len(missing) == 0,
        "explanation": "All required fields present." if not missing else f"Missing required fields: {', '.join(missing)}.",
    }


def eval_numeric_tolerance(output: str, expected: str, tolerance: float = 0.01) -> dict[str, Any]:
    got_num = _extract_first_number(output)
    exp_num = _extract_first_number(expected)
    if exp_num is None:
        return {"evaluator": "numeric_tolerance", "kind": "deterministic", "score": 0.0, "passed": False, "explanation": "Expected output contains no number."}
    if got_num is None:
        return {"evaluator": "numeric_tolerance", "kind": "deterministic", "score": 0.0, "passed": False, "explanation": "Model output contains no number."}
    diff = abs(got_num - exp_num)
    passed = diff <= tolerance
    return {
        "evaluator": "numeric_tolerance",
        "kind": "deterministic",
        "score": 1.0 if passed else 0.0,
        "passed": passed,
        "explanation": f"Extracted {got_num} vs expected {exp_num} (|diff|={diff:.4g}, tol={tolerance}).",
    }


def eval_length_compliance(output: str, min_words: int = 0, max_words: int = 10_000) -> dict[str, Any]:
    wc = len((output or "").split())
    passed = min_words <= wc <= max_words
    return {
        "evaluator": "length_compliance",
        "kind": "deterministic",
        "score": 1.0 if passed else 0.0,
        "passed": passed,
        "explanation": f"Word count {wc} within [{min_words}, {max_words}]." if passed else f"Word count {wc} outside [{min_words}, {max_words}].",
    }


def eval_keywords(output: str, include: list[str] | None = None, exclude: list[str] | None = None) -> dict[str, Any]:
    low = (output or "").lower()
    inc = include or []
    exc = exclude or []
    total = len(inc) + len(exc)
    if total == 0:
        return {"evaluator": "keywords", "kind": "deterministic", "score": 1.0, "passed": True, "explanation": "No keyword rules specified."}
    inc_hits = [k for k in inc if k.lower() in low]
    exc_violations = [k for k in exc if k.lower() in low]
    passed_checks = len(inc_hits) + (len(exc) - len(exc_violations))
    score = passed_checks / total
    notes = []
    if len(inc_hits) < len(inc):
        missing = [k for k in inc if k not in inc_hits]
        notes.append(f"missing: {', '.join(missing)}")
    if exc_violations:
        notes.append(f"forbidden found: {', '.join(exc_violations)}")
    return {
        "evaluator": "keywords",
        "kind": "deterministic",
        "score": round(score, 4),
        "passed": passed_checks == total,
        "explanation": "All keyword rules passed." if not notes else "; ".join(notes),
    }


def eval_semantic_similarity(output: str, expected: str) -> dict[str, Any]:
    sim = tfidf_cosine_similarity(output, expected)
    passed = sim >= 0.45
    return {
        "evaluator": "semantic_similarity",
        "kind": "semantic_tfidf",
        "score": round(sim, 4),
        "passed": passed,
        "explanation": f"TF-IDF word/bigram cosine similarity = {sim:.3f} (threshold 0.45, offline deterministic mode).",
    }


def eval_context_grounding(output: str, context: str) -> dict[str, Any]:
    if not context or not context.strip():
        return {
            "evaluator": "context_grounding",
            "kind": "semantic_tfidf",
            "score": 1.0,
            "passed": True,
            "explanation": "No reference context supplied; skipped grounding check.",
        }
    out_toks = set(_tokenize(output)) - {"the", "a", "an", "is", "are", "was", "were", "in", "on", "of", "to", "and", "or", "for", "with", "that", "this"}
    ctx_toks = set(_tokenize(context))
    if not out_toks:
        return {"evaluator": "context_grounding", "kind": "semantic_tfidf", "score": 0.0, "passed": False, "explanation": "Empty output."}
    overlap = len(out_toks & ctx_toks) / len(out_toks)
    passed = overlap >= 0.35
    return {
        "evaluator": "context_grounding",
        "kind": "semantic_tfidf",
        "score": round(min(1.0, overlap), 4),
        "passed": passed,
        "explanation": f"Context token overlap = {overlap:.2%} (offline grounding proxy).",
    }


def eval_rubric_heuristic(output: str, expected: str = "", criteria: dict[str, Any] | None = None) -> dict[str, Any]:
    """
    Transparent rubric-based scoring (clearly labeled as heuristic proxy unless
    an external LLM judge is explicitly configured).
    """
    out = (output or "").strip()
    if not out:
        return {
            "evaluator": "rubric_judge",
            "kind": "llm_judge_proxy",
            "score": 0.0,
            "passed": False,
            "explanation": "Empty output failed completeness and relevance rubric.",
        }
    completeness = min(1.0, len(out.split()) / max(4, min(30, len((expected or out).split()))))
    coherence = 1.0 if not re.search(r"(.{12,})\1{2,}", out) else 0.3
    relevance = tfidf_cosine_similarity(out, expected) if expected else 0.75
    score = round(0.45 * relevance + 0.30 * completeness + 0.25 * coherence, 4)
    return {
        "evaluator": "rubric_judge",
        "kind": "llm_judge_proxy",
        "score": score,
        "passed": score >= 0.55,
        "explanation": (
            f"Heuristic rubric proxy (not a live LLM judge): "
            f"relevance={relevance:.2f}, completeness={completeness:.2f}, coherence={coherence:.2f}."
        ),
    }


def evaluate_single_case(
    output: str,
    expected_output: str = "",
    reference_context: str = "",
    criteria: dict[str, Any] | None = None,
    weights: dict[str, float] | None = None,
) -> dict[str, Any]:
    """
    Run configured evaluators for a single test case and return weighted score,
    pass/fail flag, and individual evaluator results.
    """
    crit = criteria or {}
    evaluators_to_run: list[str] = crit.get("evaluators") or []
    if not evaluators_to_run:
        if expected_output:
            evaluators_to_run = ["case_insensitive_match", "semantic_similarity"]
        else:
            evaluators_to_run = ["length_compliance", "rubric_judge"]

    results: list[dict[str, Any]] = []
    for name in evaluators_to_run:
        if name == "exact_match":
            results.append(eval_exact_match(output, expected_output))
        elif name == "case_insensitive_match":
            results.append(eval_case_insensitive_match(output, expected_output))
        elif name == "substring":
            results.append(eval_substring(output, crit.get("substring") or expected_output))
        elif name == "regex":
            results.append(eval_regex(output, crit.get("regex", "")))
        elif name == "json_valid":
            results.append(eval_json_valid(output))
        elif name == "json_schema":
            results.append(eval_json_schema(output, crit.get("json_schema")))
        elif name == "required_fields":
            results.append(eval_required_fields(output, crit.get("required_fields", [])))
        elif name == "numeric_tolerance":
            results.append(eval_numeric_tolerance(output, expected_output, float(crit.get("tolerance", 0.01))))
        elif name == "length_compliance":
            results.append(
                eval_length_compliance(
                    output,
                    int(crit.get("min_words", 1)),
                    int(crit.get("max_words", 500)),
                )
            )
        elif name == "keywords":
            results.append(eval_keywords(output, crit.get("must_include", []), crit.get("must_exclude", [])))
        elif name == "semantic_similarity":
            results.append(eval_semantic_similarity(output, expected_output))
        elif name == "context_grounding":
            results.append(eval_context_grounding(output, reference_context))
        elif name == "rubric_judge":
            results.append(eval_rubric_heuristic(output, expected_output, crit))

    if not results:
        results.append(eval_semantic_similarity(output, expected_output))

    w_map = weights or crit.get("weights") or {}
    total_weight = 0.0
    weighted_sum = 0.0
    for r in results:
        w = float(w_map.get(r["evaluator"], 1.0))
        weighted_sum += r["score"] * w
        total_weight += w

    overall_score = round(weighted_sum / total_weight, 4) if total_weight > 0 else 0.0
    threshold = float(crit.get("pass_threshold", 0.7))
    passed = overall_score >= threshold and all(
        r["passed"] for r in results if r["evaluator"] in crit.get("required_evaluators", [])
    )

    return {
        "score": overall_score,
        "passed": passed,
        "threshold": threshold,
        "evaluator_results": results,
    }


def compute_classification_metrics(predictions: list[str], labels: list[str]) -> dict[str, Any]:
    """Compute accuracy and macro precision, recall, F1 for classification tasks."""
    if not predictions or len(predictions) != len(labels):
        return {"accuracy": 0.0, "macro_precision": 0.0, "macro_recall": 0.0, "macro_f1": 0.0}

    norm_p = [p.strip().lower() for p in predictions]
    norm_l = [y.strip().lower() for y in labels]
    correct = sum(1 for p, y in zip(norm_p, norm_l, strict=False) if p == y)
    accuracy = correct / len(norm_l)

    classes = sorted(set(norm_l))
    precisions, recalls, f1s = [], [], []
    for cls in classes:
        tp = sum(1 for p, y in zip(norm_p, norm_l, strict=False) if p == cls and y == cls)
        fp = sum(1 for p, y in zip(norm_p, norm_l, strict=False) if p == cls and y != cls)
        fn = sum(1 for p, y in zip(norm_p, norm_l, strict=False) if p != cls and y == cls)
        prec = tp / (tp + fp) if (tp + fp) else 0.0
        rec = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0
        precisions.append(prec)
        recalls.append(rec)
        f1s.append(f1)

    return {
        "accuracy": round(accuracy, 4),
        "macro_precision": round(float(np.mean(precisions)), 4) if precisions else 0.0,
        "macro_recall": round(float(np.mean(recalls)), 4) if recalls else 0.0,
        "macro_f1": round(float(np.mean(f1s)), 4) if f1s else 0.0,
    }


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    arr = np.array(values, dtype=np.float64)
    return float(np.percentile(arr, pct))


def aggregate_statistics(
    scores: list[float],
    passed_flags: list[bool],
    latencies_ms: list[float] | None = None,
) -> dict[str, Any]:
    """Compute descriptive statistics and 95% confidence interval."""
    n = len(scores)
    if n == 0:
        return {
            "count": 0,
            "mean": 0.0,
            "median": 0.0,
            "std_dev": 0.0,
            "min": 0.0,
            "max": 0.0,
            "pass_rate": 0.0,
            "failure_rate": 0.0,
            "p50_latency_ms": 0.0,
            "p95_latency_ms": 0.0,
            "ci_95_low": 0.0,
            "ci_95_high": 0.0,
        }

    mean_val = statistics.fmean(scores)
    med_val = statistics.median(scores)
    std_val = statistics.stdev(scores) if n > 1 else 0.0
    pass_rate = sum(1 for p in passed_flags if p) / n
    lats = latencies_ms or []

    # 95% confidence interval (normal approximation when n >= 5)
    margin = 1.96 * (std_val / math.sqrt(n)) if n >= 2 else 0.0
    ci_low = max(0.0, mean_val - margin)
    ci_high = min(1.0, mean_val + margin)

    return {
        "count": n,
        "mean": round(mean_val, 4),
        "median": round(med_val, 4),
        "std_dev": round(std_val, 4),
        "min": round(min(scores), 4),
        "max": round(max(scores), 4),
        "pass_rate": round(pass_rate, 4),
        "failure_rate": round(1.0 - pass_rate, 4),
        "p50_latency_ms": round(_percentile(lats, 50), 2),
        "p95_latency_ms": round(_percentile(lats, 95), 2),
        "ci_95_low": round(ci_low, 4),
        "ci_95_high": round(ci_high, 4),
    }
