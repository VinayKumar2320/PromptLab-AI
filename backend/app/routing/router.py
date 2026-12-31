"""Engine 7: Intelligent Model Router with circuit breakers, session-isolated
caching (exact + opt-in semantic), budget enforcement, and explainable decisions."""

from __future__ import annotations

import hashlib
import threading
import time
from dataclasses import dataclass, field
from typing import Any

from backend.app.analyzers.prompt_doctor import estimate_tokens
from backend.app.core.security import contains_sensitive_data
from backend.app.evaluators.engine import tfidf_cosine_similarity
from backend.app.providers.adapters import REFERENCE_MODELS
from backend.app.providers.base import ModelMetadata

ROUTING_STRATEGIES = [
    "lowest_cost",
    "lowest_latency",
    "highest_quality",
    "balanced",
    "local_first",
    "custom",
]


@dataclass
class CircuitBreakerState:
    failure_count: int = 0
    state: str = "closed"  # closed | open | half_open
    opened_at: float = 0.0
    failure_threshold: int = 3
    cooldown_seconds: float = 30.0

    def allow_request(self) -> bool:
        if self.state == "closed":
            return True
        if self.state == "open":
            if time.monotonic() - self.opened_at >= self.cooldown_seconds:
                self.state = "half_open"
                return True
            return False
        return True  # half_open allows probe

    def record_success(self) -> None:
        self.failure_count = 0
        self.state = "closed"

    def record_failure(self) -> None:
        self.failure_count += 1
        if self.failure_count >= self.failure_threshold:
            self.state = "open"
            self.opened_at = time.monotonic()


@dataclass
class _CachedItem:
    prompt: str
    model_id: str
    provider: str
    output: str
    cost_usd: float
    created_at: float
    hits: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)


class SessionIsolatedCache:
    """Thread-safe exact + opt-in semantic cache strictly isolated per session."""

    def __init__(self, ttl_seconds: float = 3600.0, max_per_session: int = 128) -> None:
        self.ttl_seconds = ttl_seconds
        self.max_per_session = max_per_session
        self._lock = threading.Lock()
        self._exact: dict[str, dict[str, _CachedItem]] = {}
        self._semantic: dict[str, list[_CachedItem]] = {}

    def _make_key(self, model_id: str, prompt: str, system_prompt: str) -> str:
        raw = f"{model_id}||{system_prompt}||{prompt}".encode()
        return hashlib.sha256(raw).hexdigest()

    def lookup(
        self,
        session_id: str,
        model_id: str,
        prompt: str,
        system_prompt: str = "",
        *,
        allow_semantic: bool = False,
        semantic_threshold: float = 0.90,
    ) -> tuple[_CachedItem | None, str]:
        # Never cache or serve semantic hits for sensitive prompts
        if contains_sensitive_data(prompt) or contains_sensitive_data(system_prompt):
            return None, "bypassed_sensitive"

        now = time.monotonic()
        exact_key = self._make_key(model_id, prompt, system_prompt)
        with self._lock:
            bucket = self._exact.get(session_id, {})
            item = bucket.get(exact_key)
            if item and (now - item.created_at) < self.ttl_seconds:
                item.hits += 1
                return item, "exact"

            if allow_semantic:
                sem_list = self._semantic.get(session_id, [])
                best_item: _CachedItem | None = None
                best_sim = 0.0
                for cand in sem_list:
                    if (now - cand.created_at) >= self.ttl_seconds:
                        continue
                    sim = tfidf_cosine_similarity(prompt, cand.prompt)
                    if sim >= semantic_threshold and sim > best_sim:
                        best_sim = sim
                        best_item = cand
                if best_item:
                    best_item.hits += 1
                    return best_item, "semantic"

        return None, "miss"

    def store(
        self,
        session_id: str,
        model_id: str,
        provider: str,
        prompt: str,
        output: str,
        cost_usd: float,
        system_prompt: str = "",
        *,
        allow_semantic: bool = False,
    ) -> bool:
        if contains_sensitive_data(prompt) or contains_sensitive_data(system_prompt):
            return False
        key = self._make_key(model_id, prompt, system_prompt)
        item = _CachedItem(
            prompt=prompt,
            model_id=model_id,
            provider=provider,
            output=output,
            cost_usd=cost_usd,
            created_at=time.monotonic(),
        )
        with self._lock:
            bucket = self._exact.setdefault(session_id, {})
            if len(bucket) >= self.max_per_session:
                oldest_k = min(bucket, key=lambda k: bucket[k].created_at)
                bucket.pop(oldest_k, None)
            bucket[key] = item

            if allow_semantic:
                sem_list = self._semantic.setdefault(session_id, [])
                sem_list.append(item)
                if len(sem_list) > self.max_per_session:
                    sem_list.pop(0)
        return True

    def stats(self, session_id: str) -> dict[str, Any]:
        with self._lock:
            bucket = self._exact.get(session_id, {})
            return {
                "entries": len(bucket),
                "total_hits": sum(i.hits for i in bucket.values()),
            }


def estimate_task_complexity(prompt: str) -> tuple[str, float]:
    """Heuristic task complexity classifier: low | medium | high."""
    tokens = estimate_tokens(prompt)
    low = (prompt or "").lower()
    high_markers = ["architect", "prove", "multi-step", "security audit", "compare", "trade-off", "optimize", "distributed"]
    med_markers = ["extract", "json", "schema", "summarize", "classify", "analyze", "sql", "code", "debug"]

    score = 0.2
    if tokens > 300:
        score += 0.3
    elif tokens > 100:
        score += 0.15
    high_hits = sum(1 for m in high_markers if m in low)
    if high_hits >= 2:
        score += 0.55
    elif high_hits == 1:
        score += 0.4
    elif any(m in low for m in med_markers):
        score += 0.2

    score = min(1.0, score)
    if score >= 0.65:
        return "high", round(score, 2)
    if score >= 0.35:
        return "medium", round(score, 2)
    return "low", round(score, 2)


class IntelligentModelRouter:
    """Selects optimal model using strategy, complexity, cost, latency, health & budget."""

    def __init__(self) -> None:
        self._breakers: dict[str, CircuitBreakerState] = {}
        self.cache = SessionIsolatedCache()

    def get_breaker(self, provider: str) -> CircuitBreakerState:
        key = provider.lower()
        if key not in self._breakers:
            self._breakers[key] = CircuitBreakerState()
        return self._breakers[key]

    def breaker_status(self) -> dict[str, Any]:
        return {
            p: {"state": b.state, "failures": b.failure_count}
            for p, b in self._breakers.items()
        }

    def select_model(
        self,
        prompt: str,
        *,
        strategy: str = "balanced",
        require_json_schema: bool = False,
        prefer_local: bool = False,
        privacy_strict: bool = False,
        max_latency_ms: float | None = None,
        remaining_budget_usd: float = 5.0,
        available_providers: list[str] | None = None,
        custom_weights: dict[str, float] | None = None,
        expected_output_tokens: int = 250,
    ) -> dict[str, Any]:
        complexity, complexity_score = estimate_task_complexity(prompt)
        in_tokens = max(1, estimate_tokens(prompt))
        sensitive = contains_sensitive_data(prompt)

        pool: list[ModelMetadata] = []
        target_providers = available_providers or list(REFERENCE_MODELS.keys())
        for prov in target_providers:
            if prov == "custom":
                continue
            pool.extend(REFERENCE_MODELS.get(prov, []))

        if not pool:
            pool = list(REFERENCE_MODELS["demo"])

        weight_profiles = {
            "lowest_cost": {"quality": 0.15, "cost": 0.70, "latency": 0.15},
            "lowest_latency": {"quality": 0.15, "cost": 0.15, "latency": 0.70},
            "highest_quality": {"quality": 0.80, "cost": 0.10, "latency": 0.10},
            "balanced": {"quality": 0.45, "cost": 0.30, "latency": 0.25},
            "local_first": {"quality": 0.35, "cost": 0.40, "latency": 0.25},
            "custom": custom_weights or {"quality": 0.40, "cost": 0.35, "latency": 0.25},
        }
        w = weight_profiles.get(strategy, weight_profiles["balanced"])

        # Normalize custom weights safely
        w_sum = sum(max(0.0, float(v)) for v in w.values()) or 1.0
        w = {k: max(0.0, float(v)) / w_sum for k, v in w.items()}

        scored_candidates: list[dict[str, Any]] = []
        rejected: list[dict[str, Any]] = []

        for m in pool:
            est_cost = round(
                (in_tokens / 1_000_000) * m.input_cost_per_1m
                + (expected_output_tokens / 1_000_000) * m.output_cost_per_1m,
                7,
            )
            reject_reason = None
            breaker = self.get_breaker(m.provider)
            if not breaker.allow_request():
                reject_reason = f"Circuit breaker open for provider '{m.provider}'."
            elif (privacy_strict or sensitive) and not (m.is_local or m.is_demo):
                reject_reason = "Blocked by privacy preference (sensitive data requires local or demo execution)."
            elif in_tokens + expected_output_tokens > m.context_window:
                reject_reason = f"Context window {m.context_window} too small."
            elif require_json_schema and not m.supports_json_schema:
                reject_reason = "Model does not support JSON Schema output."
            elif est_cost > remaining_budget_usd:
                reject_reason = f"Estimated cost ${est_cost:.5f} exceeds remaining budget ${remaining_budget_usd:.4f}."
            elif max_latency_ms is not None and m.avg_latency_ms > max_latency_ms:
                reject_reason = f"Avg latency {m.avg_latency_ms:.0f}ms exceeds SLA {max_latency_ms:.0f}ms."

            if reject_reason:
                rejected.append({
                    "provider": m.provider,
                    "model": m.id,
                    "reason": reject_reason,
                    "estimated_cost_usd": est_cost,
                    "avg_latency_ms": m.avg_latency_ms,
                })
                continue

            # Score components [0, 1]
            cost_norm = max(0.0, 1.0 - min(1.0, est_cost / 0.005))
            latency_norm = max(0.0, 1.0 - min(1.0, m.avg_latency_ms / 1800.0))
            quality_fit = m.quality_tier
            if complexity == "low" and m.quality_tier > 0.88:
                # Penalize over-provisioning frontier models on trivial tasks
                quality_fit -= 0.06
            elif complexity == "high" and m.quality_tier < 0.80:
                quality_fit -= 0.15

            total_score = (
                w["quality"] * quality_fit
                + w["cost"] * cost_norm
                + w["latency"] * latency_norm
            )
            if (strategy == "local_first" or prefer_local) and m.is_local:
                total_score += 0.25

            scored_candidates.append({
                "provider": m.provider,
                "model": m.id,
                "display_name": m.display_name,
                "score": round(total_score, 4),
                "quality_tier": m.quality_tier,
                "estimated_cost_usd": est_cost,
                "avg_latency_ms": m.avg_latency_ms,
                "is_local": m.is_local,
                "is_demo": m.is_demo,
            })

        if not scored_candidates:
            # Automatic fallback to safest local/demo model
            fallback_m = REFERENCE_MODELS["demo"][0]
            return {
                "selected_provider": fallback_m.provider,
                "selected_model": fallback_m.id,
                "display_name": fallback_m.display_name,
                "strategy": strategy,
                "task_complexity": complexity,
                "complexity_score": complexity_score,
                "sensitive_data_detected": sensitive,
                "estimated_cost_usd": 0.0,
                "estimated_savings_usd": 0.0,
                "avg_latency_ms": fallback_m.avg_latency_ms,
                "fallback_triggered": True,
                "rationale": "All candidate models violated policy/health/budget constraints; fell back to safe demo profile.",
                "ranked_candidates": [],
                "rejected_alternatives": rejected[:10],
            }

        scored_candidates.sort(key=lambda x: x["score"], reverse=True)
        winner = scored_candidates[0]
        # Compute savings vs most expensive candidate evaluated
        max_cost = max(c["estimated_cost_usd"] for c in scored_candidates)
        savings = round(max(0.0, max_cost - winner["estimated_cost_usd"]), 7)

        for runner_up in scored_candidates[1:6]:
            rejected.append({
                "provider": runner_up["provider"],
                "model": runner_up["model"],
                "reason": f"Lower composite score ({runner_up['score']:.3f} vs {winner['score']:.3f}) under '{strategy}' policy.",
                "estimated_cost_usd": runner_up["estimated_cost_usd"],
                "avg_latency_ms": runner_up["avg_latency_ms"],
            })

        rationale = (
            f"Selected {winner['provider']}/{winner['model']} (score {winner['score']:.3f}) "
            f"for {complexity}-complexity request using '{strategy}' strategy. "
            f"Est. cost ${winner['estimated_cost_usd']:.6f}, est. latency {winner['avg_latency_ms']:.0f}ms"
            + (f", saving ${savings:.6f} vs highest-cost alternative." if savings > 0 else ".")
        )

        return {
            "selected_provider": winner["provider"],
            "selected_model": winner["model"],
            "display_name": winner["display_name"],
            "strategy": strategy,
            "task_complexity": complexity,
            "complexity_score": complexity_score,
            "sensitive_data_detected": sensitive,
            "estimated_cost_usd": winner["estimated_cost_usd"],
            "estimated_savings_usd": savings,
            "avg_latency_ms": winner["avg_latency_ms"],
            "fallback_triggered": False,
            "rationale": rationale,
            "ranked_candidates": scored_candidates[:6],
            "rejected_alternatives": rejected[:10],
        }


model_router = IntelligentModelRouter()
