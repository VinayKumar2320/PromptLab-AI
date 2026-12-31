from __future__ import annotations

import uuid
from typing import Any

import httpx


class PromptLabClient:
    """Lightweight synchronous client for PromptLab AI REST APIs."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8000",
        session_id: str | None = None,
        timeout: float = 30.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.session_id = session_id or f"sdk-{uuid.uuid4().hex}"
        self.timeout = timeout

    def _headers(self) -> dict[str, str]:
        return {"X-Session-Id": self.session_id, "Content-Type": "application/json"}

    def health(self) -> dict[str, Any]:
        r = httpx.get(f"{self.base_url}/api/v1/health", timeout=self.timeout)
        r.raise_for_status()
        return r.json()

    def analyze(self, prompt: str, task_type: str = "general") -> dict[str, Any]:
        r = httpx.post(
            f"{self.base_url}/api/v1/prompts/analyze",
            headers=self._headers(),
            json={"prompt": prompt, "task_type": task_type},
            timeout=self.timeout,
        )
        r.raise_for_status()
        return r.json()

    def optimize(
        self,
        prompt: str,
        *,
        task_type: str = "general",
        mode: str = "balanced",
        algorithm: str = "beam",
        dataset_id: str | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "prompt": prompt,
            "task_type": task_type,
            "mode": mode,
            "algorithm": algorithm,
        }
        if dataset_id:
            payload["dataset_id"] = dataset_id
        r = httpx.post(
            f"{self.base_url}/api/v1/prompts/optimize",
            headers=self._headers(),
            json=payload,
            timeout=self.timeout,
        )
        r.raise_for_status()
        return r.json()

    def evaluate(
        self,
        cases: list[dict[str, Any]],
        *,
        name: str = "SDK Evaluation",
        evaluators: list[str] | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {"name": name, "cases": cases}
        if evaluators:
            payload["evaluators"] = evaluators
        r = httpx.post(
            f"{self.base_url}/api/v1/evaluations",
            headers=self._headers(),
            json=payload,
            timeout=self.timeout,
        )
        r.raise_for_status()
        return r.json()

    def route_simulate(self, prompt: str, strategy: str = "balanced") -> dict[str, Any]:
        r = httpx.post(
            f"{self.base_url}/api/v1/router/simulate",
            headers=self._headers(),
            json={"prompt": prompt, "strategy": strategy},
            timeout=self.timeout,
        )
        r.raise_for_status()
        return r.json()

    def reliability_run(self, prompt: str, system_prompt: str = "") -> dict[str, Any]:
        r = httpx.post(
            f"{self.base_url}/api/v1/reliability/run",
            headers=self._headers(),
            json={"prompt": prompt, "system_prompt": system_prompt},
            timeout=self.timeout,
        )
        r.raise_for_status()
        return r.json()

    def regression_check(
        self,
        baseline_metrics: dict[str, float],
        candidate_metrics: dict[str, float],
        thresholds: dict[str, float],
    ) -> dict[str, Any]:
        r = httpx.post(
            f"{self.base_url}/api/v1/regression/run",
            headers=self._headers(),
            json={
                "baseline_metrics": baseline_metrics,
                "candidate_metrics": candidate_metrics,
                "thresholds": thresholds,
            },
            timeout=self.timeout,
        )
        r.raise_for_status()
        return r.json()
