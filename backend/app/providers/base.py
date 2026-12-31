"""Unified Provider Abstraction Layer — Base types and catalog metadata."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any


@dataclass
class ProviderRequest:
    provider: str
    model: str
    prompt: str
    system_prompt: str = ""
    temperature: float = 0.2
    top_p: float = 0.95
    max_tokens: int = 1024
    timeout_seconds: float = 60.0
    seed: int | None = None
    json_schema: dict[str, Any] | None = None
    api_key: str | None = None
    base_url: str | None = None


@dataclass
class ProviderResponse:
    provider: str
    model: str
    output: str
    status: str = "completed"  # completed | error | cancelled
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    ttft_ms: float | None = None
    latency_ms: float = 0.0
    estimated_cost_usd: float = 0.0
    retry_count: int = 0
    error_message: str | None = None
    metric_provenance: dict[str, str] = field(default_factory=dict)
    raw_metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ModelMetadata:
    id: str
    provider: str
    display_name: str
    context_window: int
    input_cost_per_1m: float
    output_cost_per_1m: float
    supports_json_schema: bool = True
    supports_streaming: bool = True
    is_local: bool = False
    is_demo: bool = False
    quality_tier: float = 0.80  # Reference prior, overridden by measured evals
    avg_latency_ms: float = 900.0
    discovery_source: str = "catalog_reference"
    recommended_min_ram_gb: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "provider": self.provider,
            "display_name": self.display_name,
            "context_window": self.context_window,
            "input_cost_per_1m": self.input_cost_per_1m,
            "output_cost_per_1m": self.output_cost_per_1m,
            "supports_json_schema": self.supports_json_schema,
            "supports_streaming": self.supports_streaming,
            "is_local": self.is_local,
            "is_demo": self.is_demo,
            "quality_tier": self.quality_tier,
            "avg_latency_ms": self.avg_latency_ms,
            "discovery_source": self.discovery_source,
            "recommended_min_ram_gb": self.recommended_min_ram_gb,
        }


class BaseProviderAdapter(ABC):
    provider_id: str
    display_name: str
    requires_api_key: bool = True
    supports_discovery: bool = True
    default_base_url: str = ""
    docs_url: str = ""

    @abstractmethod
    async def generate(self, req: ProviderRequest) -> ProviderResponse:
        raise NotImplementedError

    async def stream(self, req: ProviderRequest) -> AsyncIterator[str]:
        resp = await self.generate(req)
        if resp.status == "error":
            yield f"[ERROR] {resp.error_message}"
            return
        chunk_size = max(12, len(resp.output) // 16)
        for i in range(0, len(resp.output), chunk_size):
            yield resp.output[i : i + chunk_size]

    @abstractmethod
    async def list_models(self, api_key: str | None = None, base_url: str | None = None) -> list[ModelMetadata]:
        raise NotImplementedError

    async def health_check(self, api_key: str | None = None, base_url: str | None = None) -> dict[str, Any]:
        try:
            models = await self.list_models(api_key=api_key, base_url=base_url)
            return {"status": "available", "model_count": len(models)}
        except Exception as exc:
            return {"status": "unavailable", "error": str(exc)}
