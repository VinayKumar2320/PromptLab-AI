"""Concrete provider adapters supporting dynamic model discovery, retries,
exponential backoff, timeout handling, secret redaction, and honest provenance."""

from __future__ import annotations

import asyncio
import json
import re
import time
from typing import Any

import httpx

from backend.app.analyzers.prompt_doctor import estimate_tokens
from backend.app.core.config import get_settings
from backend.app.core.security import redact_secrets, validate_external_url
from backend.app.providers.base import (
    BaseProviderAdapter,
    ModelMetadata,
    ProviderRequest,
    ProviderResponse,
    is_reasoning_model,
    resolve_effective_max_tokens,
)

# Reference metadata catalog — clearly tagged discovery_source="catalog_reference".
# Dynamic API discovery overrides this whenever a provider API key or local Ollama is reachable.
REFERENCE_MODELS: dict[str, list[ModelMetadata]] = {
    "demo": [
        ModelMetadata(
            id="recorded-frontier-demo", provider="demo", display_name="Recorded Frontier Profile (Demo)",
            context_window=128000, input_cost_per_1m=2.50, output_cost_per_1m=10.00,
            is_demo=True, quality_tier=0.92, avg_latency_ms=1150, discovery_source="recorded_demo_profile",
        ),
        ModelMetadata(
            id="recorded-balanced-demo", provider="demo", display_name="Recorded Balanced Profile (Demo)",
            context_window=128000, input_cost_per_1m=0.15, output_cost_per_1m=0.60,
            is_demo=True, quality_tier=0.84, avg_latency_ms=520, discovery_source="recorded_demo_profile",
        ),
        ModelMetadata(
            id="recorded-fast-demo", provider="demo", display_name="Recorded Fast Open-Weight (Demo)",
            context_window=128000, input_cost_per_1m=0.05, output_cost_per_1m=0.08,
            is_demo=True, quality_tier=0.77, avg_latency_ms=260, discovery_source="recorded_demo_profile",
        ),
    ],
    "openai": [
        ModelMetadata("gpt-4o", "openai", "GPT-4o (Reference)", 128000, 2.50, 10.00, quality_tier=0.92, avg_latency_ms=1100),
        ModelMetadata("gpt-4o-mini", "openai", "GPT-4o mini (Reference)", 128000, 0.15, 0.60, quality_tier=0.84, avg_latency_ms=540),
    ],
    "anthropic": [
        ModelMetadata("claude-3-5-sonnet-latest", "anthropic", "Claude Sonnet (Reference)", 200000, 3.00, 15.00, quality_tier=0.93, avg_latency_ms=1250),
        ModelMetadata("claude-3-5-haiku-latest", "anthropic", "Claude Haiku (Reference)", 200000, 0.80, 4.00, quality_tier=0.83, avg_latency_ms=580),
    ],
    "gemini": [
        ModelMetadata("gemini-2.0-flash", "gemini", "Gemini Flash (Reference)", 1000000, 0.10, 0.40, quality_tier=0.87, avg_latency_ms=480),
        ModelMetadata("gemini-2.5-pro", "gemini", "Gemini Pro (Reference)", 1000000, 1.25, 5.00, quality_tier=0.93, avg_latency_ms=1350),
    ],
    "groq": [
        ModelMetadata("llama-3.3-70b-versatile", "groq", "Llama 3.3 70B (Groq)", 128000, 0.59, 0.79, quality_tier=0.86, avg_latency_ms=290),
        ModelMetadata("llama-3.1-8b-instant", "groq", "Llama 3.1 8B Instant (Groq)", 128000, 0.05, 0.08, quality_tier=0.75, avg_latency_ms=160),
    ],
    "xai": [
        ModelMetadata("grok-2-latest", "xai", "Grok 2 (Reference)", 128000, 2.00, 10.00, quality_tier=0.88, avg_latency_ms=980),
    ],
    "openrouter": [
        ModelMetadata("meta-llama/llama-3.3-70b-instruct", "openrouter", "Llama 3.3 70B (OpenRouter)", 128000, 0.12, 0.30, quality_tier=0.86, avg_latency_ms=720),
    ],
    "mistral": [
        ModelMetadata("mistral-small-latest", "mistral", "Mistral Small (Reference)", 128000, 0.20, 0.60, quality_tier=0.82, avg_latency_ms=610),
    ],
    "huggingface": [
        ModelMetadata("meta-llama/Llama-3.2-3B-Instruct", "huggingface", "Llama 3.2 3B (HF Inference)", 32000, 0.0, 0.0, quality_tier=0.72, avg_latency_ms=850),
    ],
    "ollama": [
        ModelMetadata("llama3.2:3b", "ollama", "Llama 3.2 3B (Local M1 Pro)", 32000, 0.0, 0.0, is_local=True, quality_tier=0.74, avg_latency_ms=620, recommended_min_ram_gb=4),
        ModelMetadata("qwen2.5:7b", "ollama", "Qwen 2.5 7B (Local M1 Pro)", 32000, 0.0, 0.0, is_local=True, quality_tier=0.82, avg_latency_ms=1100, recommended_min_ram_gb=8),
        ModelMetadata("mistral:7b", "ollama", "Mistral 7B (Local M1 Pro)", 32000, 0.0, 0.0, is_local=True, quality_tier=0.79, avg_latency_ms=1050, recommended_min_ram_gb=8),
    ],
    "custom": [
        ModelMetadata("custom-openai-compatible", "custom", "Custom OpenAI-Compatible Endpoint", 32000, 0.0, 0.0, quality_tier=0.80, avg_latency_ms=800),
    ],
}


def estimate_cost_usd(provider: str, model: str, input_tokens: int, output_tokens: int) -> float:
    for m in REFERENCE_MODELS.get(provider, []):
        if m.id == model:
            return round((input_tokens / 1_000_000) * m.input_cost_per_1m + (output_tokens / 1_000_000) * m.output_cost_per_1m, 7)
    return 0.0


async def _post_with_retry(
    url: str,
    headers: dict[str, str],
    payload: dict[str, Any],
    timeout_seconds: float,
    max_retries: int = 2,
) -> tuple[httpx.Response, int]:
    """Execute HTTP POST with exponential backoff on transient 429/5xx failures."""
    last_exc: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            # Disable HTTP redirects to prevent SSRF bypass via 301/302 Location headers
            async with httpx.AsyncClient(timeout=timeout_seconds, follow_redirects=False) as client:
                resp = await client.post(url, headers=headers, json=payload)
            if resp.status_code in {429, 500, 502, 503, 504} and attempt < max_retries:
                await asyncio.sleep(0.4 * (2 ** attempt))
                continue
            return resp, attempt
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            last_exc = exc
            if attempt < max_retries:
                await asyncio.sleep(0.4 * (2 ** attempt))
                continue
            raise
    if last_exc:
        raise last_exc
    raise RuntimeError("Request failed without response")


class DemoRecordedAdapter(BaseProviderAdapter):
    """
    Transparent Instant Demo adapter.
    NEVER pretends to be live LLM inference: returns structured deterministic preview
    and explicitly flags metric_provenance='demo_deterministic_preview'.
    """

    provider_id = "demo"
    display_name = "Instant Demo (Recorded & Deterministic)"
    requires_api_key = False
    supports_discovery = False
    docs_url = ""

    async def generate(self, req: ProviderRequest) -> ProviderResponse:
        t0 = time.perf_counter()
        await asyncio.sleep(0.03)
        in_tok = estimate_tokens(req.system_prompt + "\n" + req.prompt)

        wants_json = "json" in req.prompt.lower() or "json" in req.system_prompt.lower() or bool(req.json_schema)
        if wants_json:
            body = json.dumps(
                {
                    "mode": "instant_demo_deterministic_preview",
                    "model_profile": req.model,
                    "note": "No live API key supplied; provide a key or enable Ollama for live inference.",
                    "prompt_tokens_estimated": in_tok,
                },
                indent=2,
            )
        else:
            body = (
                f"[DEMO PREVIEW — {req.model}]\n"
                "This is a deterministic offline preview (NOT a live LLM response).\n"
                f"- Estimated prompt tokens: {in_tok}\n"
                f"- System instructions present: {'yes' if req.system_prompt.strip() else 'no'}\n"
                "- To run live inference, add a session-scoped API key in Settings or connect local Ollama."
            )

        out_tok = estimate_tokens(body)
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
        return ProviderResponse(
            provider=self.provider_id,
            model=req.model,
            output=body,
            status="completed",
            input_tokens=in_tok,
            output_tokens=out_tok,
            total_tokens=in_tok + out_tok,
            ttft_ms=elapsed_ms,
            latency_ms=elapsed_ms,
            estimated_cost_usd=0.0,
            metric_provenance={
                "response": "demo_deterministic_preview",
                "tokens": "estimated",
                "latency": "measured_local_preview",
                "cost": "zero_demo_mode",
            },
        )

    async def list_models(self, api_key: str | None = None, base_url: str | None = None) -> list[ModelMetadata]:
        return REFERENCE_MODELS["demo"]


class OpenAICompatibleAdapter(BaseProviderAdapter):
    """Reusable adapter for OpenAI, Groq, xAI Grok, OpenRouter, Mistral, and custom endpoints."""

    def __init__(
        self,
        provider_id: str,
        display_name: str,
        default_base_url: str,
        docs_url: str = "",
        requires_api_key: bool = True,
    ) -> None:
        self.provider_id = provider_id
        self.display_name = display_name
        self.default_base_url = default_base_url.rstrip("/")
        self.docs_url = docs_url
        self.requires_api_key = requires_api_key

    async def generate(self, req: ProviderRequest) -> ProviderResponse:
        if self.requires_api_key and not req.api_key:
            return ProviderResponse(
                provider=self.provider_id,
                model=req.model,
                output="",
                status="error",
                error_message=f"API key required for {self.display_name}. Add a session key in Settings.",
            )
        base = validate_external_url(req.base_url or self.default_base_url, allow_ollama_local=(self.provider_id == "custom"))
        messages: list[dict[str, str]] = []
        if req.system_prompt.strip():
            messages.append({"role": "system", "content": req.system_prompt.strip()})
        messages.append({"role": "user", "content": req.prompt})

        payload: dict[str, Any] = {
            "model": req.model,
            "messages": messages,
            "temperature": req.temperature,
            "top_p": req.top_p,
            "max_tokens": resolve_effective_max_tokens(self.provider_id, req.model, req.max_tokens),
        }
        token_budget = payload["max_tokens"]
        if req.seed is not None:
            payload["seed"] = req.seed
        if req.json_schema:
            payload["response_format"] = {"type": "json_object"}

        headers = {"Content-Type": "application/json"}
        if req.api_key:
            headers["Authorization"] = f"Bearer {req.api_key}"

        t0 = time.perf_counter()
        try:
            resp, retries = await _post_with_retry(
                f"{base}/chat/completions", headers, payload, req.timeout_seconds
            )
            elapsed = round((time.perf_counter() - t0) * 1000, 2)
            if resp.status_code >= 400:
                return ProviderResponse(
                    provider=self.provider_id,
                    model=req.model,
                    output="",
                    status="error",
                    latency_ms=elapsed,
                    retry_count=retries,
                    failure_category="provider_error",
                    token_budget_used=token_budget,
                    error_message=redact_secrets(f"HTTP {resp.status_code}: {resp.text[:300]}"),
                )
            data = resp.json()
            choice = data.get("choices", [{}])[0]
            text = (choice.get("message", {}).get("content") or "").strip()
            finish_reason = choice.get("finish_reason")
            usage = data.get("usage") or {}
            in_tok = int(usage.get("prompt_tokens") or estimate_tokens(req.prompt))
            out_tok = int(usage.get("completion_tokens") or estimate_tokens(text))
            reason_tok = int((usage.get("completion_tokens_details") or {}).get("reasoning_tokens") or 0)
            tok_prov = "measured" if usage else "estimated"
            fail_cat = None
            if not text:
                fail_cat = "truncated" if finish_reason == "length" else "empty_response"
            elif finish_reason == "length":
                fail_cat = "truncated"
            return ProviderResponse(
                provider=self.provider_id,
                model=req.model,
                output=text,
                status="completed",
                input_tokens=in_tok,
                output_tokens=out_tok,
                reasoning_tokens=reason_tok,
                total_tokens=in_tok + out_tok,
                ttft_ms=None,
                latency_ms=elapsed,
                estimated_cost_usd=estimate_cost_usd(self.provider_id, req.model, in_tok, out_tok),
                retry_count=retries,
                finish_reason=finish_reason,
                failure_category=fail_cat,
                token_budget_used=token_budget,
                metric_provenance={
                    "response": "live_inference",
                    "tokens": tok_prov,
                    "latency": "measured",
                    "cost": "estimated",
                },
            )
        except httpx.TimeoutException as exc:
            elapsed = round((time.perf_counter() - t0) * 1000, 2)
            return ProviderResponse(
                provider=self.provider_id,
                model=req.model,
                output="",
                status="error",
                latency_ms=elapsed,
                failure_category="timeout",
                token_budget_used=token_budget,
                error_message=redact_secrets(str(exc)),
            )
        except Exception as exc:
            elapsed = round((time.perf_counter() - t0) * 1000, 2)
            return ProviderResponse(
                provider=self.provider_id,
                model=req.model,
                output="",
                status="error",
                latency_ms=elapsed,
                failure_category="provider_error",
                token_budget_used=token_budget,
                error_message=redact_secrets(str(exc)),
            )

    async def list_models(self, api_key: str | None = None, base_url: str | None = None) -> list[ModelMetadata]:
        if self.requires_api_key and not api_key:
            return REFERENCE_MODELS.get(self.provider_id, [])
        base = validate_external_url(base_url or self.default_base_url, allow_ollama_local=(self.provider_id == "custom"))
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(f"{base}/models", headers=headers)
            if resp.status_code != 200:
                return REFERENCE_MODELS.get(self.provider_id, [])
            items = resp.json().get("data", [])
            models = [
                ModelMetadata(
                    id=str(item.get("id")),
                    provider=self.provider_id,
                    display_name=str(item.get("id")),
                    context_window=int(item.get("context_length") or 128000),
                    input_cost_per_1m=0.0,
                    output_cost_per_1m=0.0,
                    discovery_source="live_api_discovery",
                )
                for item in items[:50]
                if item.get("id")
            ]
            return models or REFERENCE_MODELS.get(self.provider_id, [])
        except Exception:
            return REFERENCE_MODELS.get(self.provider_id, [])


class AnthropicAdapter(BaseProviderAdapter):
    provider_id = "anthropic"
    display_name = "Anthropic Claude"
    default_base_url = "https://api.anthropic.com/v1"
    docs_url = "https://docs.anthropic.com/"

    async def generate(self, req: ProviderRequest) -> ProviderResponse:
        if not req.api_key:
            return ProviderResponse(
                provider=self.provider_id, model=req.model, output="", status="error",
                error_message="API key required for Anthropic Claude.",
            )
        base = validate_external_url(req.base_url or self.default_base_url)
        payload: dict[str, Any] = {
            "model": req.model,
            "max_tokens": req.max_tokens,
            "temperature": req.temperature,
            "messages": [{"role": "user", "content": req.prompt}],
        }
        if req.system_prompt.strip():
            payload["system"] = req.system_prompt.strip()
        headers = {
            "Content-Type": "application/json",
            "x-api-key": req.api_key,
            "anthropic-version": "2023-06-01",
        }
        t0 = time.perf_counter()
        try:
            resp, retries = await _post_with_retry(f"{base}/messages", headers, payload, req.timeout_seconds)
            elapsed = round((time.perf_counter() - t0) * 1000, 2)
            if resp.status_code >= 400:
                return ProviderResponse(
                    provider=self.provider_id, model=req.model, output="", status="error",
                    latency_ms=elapsed, retry_count=retries,
                    error_message=redact_secrets(f"HTTP {resp.status_code}: {resp.text[:300]}"),
                )
            data = resp.json()
            text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
            usage = data.get("usage") or {}
            in_tok = int(usage.get("input_tokens") or estimate_tokens(req.prompt))
            out_tok = int(usage.get("output_tokens") or estimate_tokens(text))
            return ProviderResponse(
                provider=self.provider_id, model=req.model, output=text, status="completed",
                input_tokens=in_tok, output_tokens=out_tok, total_tokens=in_tok + out_tok,
                latency_ms=elapsed,
                estimated_cost_usd=estimate_cost_usd(self.provider_id, req.model, in_tok, out_tok),
                retry_count=retries,
                metric_provenance={"response": "live_inference", "tokens": "measured" if usage else "estimated", "latency": "measured", "cost": "estimated"},
            )
        except Exception as exc:
            return ProviderResponse(
                provider=self.provider_id, model=req.model, output="", status="error",
                latency_ms=round((time.perf_counter() - t0) * 1000, 2),
                error_message=redact_secrets(str(exc)),
            )

    async def list_models(self, api_key: str | None = None, base_url: str | None = None) -> list[ModelMetadata]:
        if not api_key:
            return REFERENCE_MODELS["anthropic"]
        base = validate_external_url(base_url or self.default_base_url)
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(f"{base}/models", headers={"x-api-key": api_key, "anthropic-version": "2023-06-01"})
            if resp.status_code != 200:
                return REFERENCE_MODELS["anthropic"]
            items = resp.json().get("data", [])
            return [
                ModelMetadata(
                    id=str(m["id"]), provider="anthropic", display_name=str(m.get("display_name") or m["id"]),
                    context_window=200000, input_cost_per_1m=0.0, output_cost_per_1m=0.0,
                    discovery_source="live_api_discovery",
                )
                for m in items if m.get("id")
            ] or REFERENCE_MODELS["anthropic"]
        except Exception:
            return REFERENCE_MODELS["anthropic"]


class GeminiAdapter(BaseProviderAdapter):
    provider_id = "gemini"
    display_name = "Google Gemini"
    default_base_url = "https://generativelanguage.googleapis.com/v1beta"
    docs_url = "https://ai.google.dev/"

    async def generate(self, req: ProviderRequest) -> ProviderResponse:
        if not req.api_key:
            return ProviderResponse(
                provider=self.provider_id, model=req.model, output="", status="error",
                failure_category="provider_error",
                error_message="API key required for Google Gemini.",
            )
        base = validate_external_url(req.base_url or self.default_base_url)
        token_budget = resolve_effective_max_tokens(self.provider_id, req.model, req.max_tokens)
        # Pass API key via header instead of URL query parameter
        headers = {"Content-Type": "application/json", "x-goog-api-key": req.api_key}
        t0 = time.perf_counter()
        total_retries = 0

        # Max 2 attempts: 2nd attempt ONLY triggers on recoverable MAX_TOKENS truncation/empty output
        max_budget_attempts = 2 if req.adaptive_retry_on_truncation else 1
        current_budget = token_budget
        last_resp: ProviderResponse | None = None

        for b_attempt in range(max_budget_attempts):
            payload: dict[str, Any] = {
                "contents": [{"parts": [{"text": req.prompt}]}],
                "generationConfig": {
                    "temperature": req.temperature,
                    "topP": req.top_p,
                    "maxOutputTokens": current_budget,
                },
            }
            if req.system_prompt.strip():
                payload["systemInstruction"] = {"parts": [{"text": req.system_prompt.strip()}]}
            if req.json_schema:
                payload["generationConfig"]["responseMimeType"] = "application/json"

            try:
                resp, retries = await _post_with_retry(
                    f"{base}/models/{req.model}:generateContent", headers, payload, req.timeout_seconds
                )
                total_retries += retries
                elapsed = round((time.perf_counter() - t0) * 1000, 2)
                if resp.status_code >= 400:
                    return ProviderResponse(
                        provider=self.provider_id, model=req.model, output="", status="error",
                        latency_ms=elapsed, retry_count=total_retries,
                        failure_category="provider_error",
                        token_budget_used=current_budget,
                        error_message=redact_secrets(f"HTTP {resp.status_code}: {resp.text[:300]}"),
                    )
                data = resp.json()
                cand = data.get("candidates", [{}])[0]
                parts = cand.get("content", {}).get("parts", [])
                text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
                finish_reason = cand.get("finishReason")
                usage = data.get("usageMetadata") or {}
                in_tok = int(usage.get("promptTokenCount") or estimate_tokens(req.prompt))
                out_tok = int(usage.get("candidatesTokenCount") or estimate_tokens(text))
                reason_tok = int(usage.get("thoughtsTokenCount") or 0)

                fail_cat = None
                if not text:
                    fail_cat = "truncated" if finish_reason == "MAX_TOKENS" else "empty_response"
                elif finish_reason == "MAX_TOKENS":
                    fail_cat = "truncated"

                last_resp = ProviderResponse(
                    provider=self.provider_id, model=req.model, output=text, status="completed",
                    input_tokens=in_tok, output_tokens=out_tok, reasoning_tokens=reason_tok,
                    total_tokens=in_tok + out_tok + reason_tok,
                    latency_ms=elapsed,
                    estimated_cost_usd=estimate_cost_usd(self.provider_id, req.model, in_tok, out_tok + reason_tok),
                    retry_count=total_retries,
                    finish_reason=finish_reason,
                    failure_category=fail_cat,
                    token_budget_used=current_budget,
                    metric_provenance={"response": "live_inference", "tokens": "measured" if usage else "estimated", "latency": "measured", "cost": "estimated"},
                )
                # Bounded adaptive retry ONLY for recoverable token-budget truncation/empty output
                if fail_cat in {"truncated", "empty_response"} and b_attempt + 1 < max_budget_attempts and current_budget < 2048:
                    current_budget = min(2048, max(current_budget * 2, 512))
                    total_retries += 1
                    continue
                return last_resp
            except httpx.TimeoutException as exc:
                return ProviderResponse(
                    provider=self.provider_id, model=req.model, output="", status="error",
                    latency_ms=round((time.perf_counter() - t0) * 1000, 2),
                    retry_count=total_retries,
                    failure_category="timeout",
                    token_budget_used=current_budget,
                    error_message=redact_secrets(str(exc)),
                )
            except Exception as exc:
                return ProviderResponse(
                    provider=self.provider_id, model=req.model, output="", status="error",
                    latency_ms=round((time.perf_counter() - t0) * 1000, 2),
                    retry_count=total_retries,
                    failure_category="provider_error",
                    token_budget_used=current_budget,
                    error_message=redact_secrets(str(exc)),
                )
        return last_resp or ProviderResponse(provider=self.provider_id, model=req.model, output="", status="error", failure_category="provider_error")

    async def list_models(self, api_key: str | None = None, base_url: str | None = None) -> list[ModelMetadata]:
        if not api_key:
            return REFERENCE_MODELS["gemini"]
        base = validate_external_url(base_url or self.default_base_url)
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(f"{base}/models", headers={"x-goog-api-key": api_key})
            if resp.status_code != 200:
                return REFERENCE_MODELS["gemini"]
            items = resp.json().get("models", [])
            models = [
                ModelMetadata(
                    id=str(m["name"]).replace("models/", ""),
                    provider="gemini",
                    display_name=str(m.get("displayName") or m["name"]),
                    context_window=int(m.get("inputTokenLimit") or 1000000),
                    input_cost_per_1m=0.0,
                    output_cost_per_1m=0.0,
                    discovery_source="live_api_discovery",
                )
                for m in items
                if "generateContent" in m.get("supportedGenerationMethods", [])
            ]
            return models[:40] or REFERENCE_MODELS["gemini"]
        except Exception:
            return REFERENCE_MODELS["gemini"]


class HuggingFaceAdapter(BaseProviderAdapter):
    provider_id = "huggingface"
    display_name = "Hugging Face Inference"
    default_base_url = "https://api-inference.huggingface.co/models"
    docs_url = "https://huggingface.co/docs/api-inference"

    async def generate(self, req: ProviderRequest) -> ProviderResponse:
        if not req.api_key:
            return ProviderResponse(
                provider=self.provider_id, model=req.model, output="", status="error",
                error_message="Hugging Face API token required.",
            )
        base = validate_external_url(req.base_url or self.default_base_url)
        headers = {"Authorization": f"Bearer {req.api_key}", "Content-Type": "application/json"}
        payload = {
            "inputs": f"{req.system_prompt}\n\n{req.prompt}".strip(),
            "parameters": {"max_new_tokens": req.max_tokens, "temperature": max(0.01, req.temperature)},
        }
        t0 = time.perf_counter()
        try:
            resp, retries = await _post_with_retry(f"{base}/{req.model}", headers, payload, req.timeout_seconds)
            elapsed = round((time.perf_counter() - t0) * 1000, 2)
            if resp.status_code >= 400:
                return ProviderResponse(
                    provider=self.provider_id, model=req.model, output="", status="error",
                    latency_ms=elapsed, retry_count=retries,
                    error_message=redact_secrets(f"HTTP {resp.status_code}: {resp.text[:300]}"),
                )
            data = resp.json()
            text = data[0].get("generated_text", "") if isinstance(data, list) and data else str(data)
            in_tok = estimate_tokens(req.prompt)
            out_tok = estimate_tokens(text)
            return ProviderResponse(
                provider=self.provider_id, model=req.model, output=text, status="completed",
                input_tokens=in_tok, output_tokens=out_tok, total_tokens=in_tok + out_tok,
                latency_ms=elapsed, estimated_cost_usd=0.0, retry_count=retries,
                metric_provenance={"response": "live_inference", "tokens": "estimated", "latency": "measured", "cost": "unavailable"},
            )
        except Exception as exc:
            return ProviderResponse(
                provider=self.provider_id, model=req.model, output="", status="error",
                latency_ms=round((time.perf_counter() - t0) * 1000, 2),
                error_message=redact_secrets(str(exc)),
            )

    async def list_models(self, api_key: str | None = None, base_url: str | None = None) -> list[ModelMetadata]:
        return REFERENCE_MODELS["huggingface"]


class OllamaAdapter(BaseProviderAdapter):
    provider_id = "ollama"
    display_name = "Ollama (Local Inference)"
    requires_api_key = False
    supports_discovery = True
    default_base_url = "http://127.0.0.1:11434"
    docs_url = "https://ollama.com/"

    async def generate(self, req: ProviderRequest) -> ProviderResponse:
        settings = get_settings()
        if not settings.allow_local_ollama:
            return ProviderResponse(
                provider=self.provider_id, model=req.model, output="", status="error",
                error_message="Local Ollama is disabled in this hosted deployment. Run PromptLab AI locally to use Ollama.",
            )
        base = validate_external_url(req.base_url or settings.ollama_base_url, allow_ollama_local=True)
        token_budget = resolve_effective_max_tokens(self.provider_id, req.model, req.max_tokens)
        payload: dict[str, Any] = {
            "model": req.model,
            "prompt": req.prompt,
            "stream": False,
            "keep_alive": settings.ollama_keep_alive,
            "options": {
                "temperature": req.temperature,
                "top_p": req.top_p,
                "num_predict": token_budget,
            },
        }
        if req.disable_thinking and is_reasoning_model(self.provider_id, req.model):
            payload["think"] = False
        if req.system_prompt.strip():
            payload["system"] = req.system_prompt.strip()
        if req.json_schema:
            payload["format"] = "json"
        if req.seed is not None:
            payload["options"]["seed"] = req.seed

        t0 = time.perf_counter()
        try:
            resp, retries = await _post_with_retry(f"{base}/api/generate", {}, payload, req.timeout_seconds, max_retries=1)
            elapsed = round((time.perf_counter() - t0) * 1000, 2)
            if resp.status_code >= 400:
                return ProviderResponse(
                    provider=self.provider_id, model=req.model, output="", status="error",
                    latency_ms=elapsed, retry_count=retries,
                    failure_category="provider_error",
                    token_budget_used=token_budget,
                    error_message=redact_secrets(f"Ollama HTTP {resp.status_code}: {resp.text[:300]}"),
                )
            data = resp.json()
            raw_text = data.get("response", "")
            think_blocks = re.findall(r"<think>(.*?)</think>", raw_text, flags=re.DOTALL)
            reason_tok = sum(estimate_tokens(b) for b in think_blocks)
            clean_text = re.sub(r"<think>.*?</think>", "", raw_text, flags=re.DOTALL).strip()
            done_reason = data.get("done_reason")
            in_tok = int(data.get("prompt_eval_count") or estimate_tokens(req.prompt))
            out_tok = int(data.get("eval_count") or estimate_tokens(raw_text))
            fail_cat = None
            if not clean_text:
                fail_cat = "truncated" if done_reason == "length" else "empty_response"
            elif done_reason == "length":
                fail_cat = "truncated"
            return ProviderResponse(
                provider=self.provider_id, model=req.model, output=clean_text, status="completed",
                input_tokens=in_tok, output_tokens=out_tok, reasoning_tokens=reason_tok,
                total_tokens=in_tok + out_tok,
                latency_ms=elapsed, estimated_cost_usd=0.0, retry_count=retries,
                finish_reason=done_reason,
                failure_category=fail_cat,
                token_budget_used=token_budget,
                metric_provenance={"response": "local_ollama_inference", "tokens": "measured", "latency": "measured", "cost": "zero_local"},
            )
        except httpx.TimeoutException as exc:
            return ProviderResponse(
                provider=self.provider_id, model=req.model, output="", status="error",
                latency_ms=round((time.perf_counter() - t0) * 1000, 2),
                failure_category="timeout",
                token_budget_used=token_budget,
                error_message=f"Local Ollama timeout at {base}: {redact_secrets(str(exc))}",
            )
        except Exception as exc:
            return ProviderResponse(
                provider=self.provider_id, model=req.model, output="", status="error",
                latency_ms=round((time.perf_counter() - t0) * 1000, 2),
                failure_category="provider_error",
                token_budget_used=token_budget,
                error_message=f"Could not reach local Ollama at {base}: {redact_secrets(str(exc))}",
            )

    async def list_models(self, api_key: str | None = None, base_url: str | None = None) -> list[ModelMetadata]:
        settings = get_settings()
        if not settings.allow_local_ollama:
            return REFERENCE_MODELS["ollama"]
        base = validate_external_url(base_url or settings.ollama_base_url, allow_ollama_local=True)
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                resp = await client.get(f"{base}/api/tags")
            if resp.status_code != 200:
                return REFERENCE_MODELS["ollama"]
            items = resp.json().get("models", [])
            models = [
                ModelMetadata(
                    id=str(m.get("name")),
                    provider="ollama",
                    display_name=f"{m.get('name')} (Local Installed)",
                    context_window=32768,
                    input_cost_per_1m=0.0,
                    output_cost_per_1m=0.0,
                    is_local=True,
                    discovery_source="live_local_ollama",
                )
                for m in items if m.get("name")
            ]
            return models or REFERENCE_MODELS["ollama"]
        except Exception:
            return REFERENCE_MODELS["ollama"]


PROVIDER_REGISTRY: dict[str, BaseProviderAdapter] = {
    "demo": DemoRecordedAdapter(),
    "openai": OpenAICompatibleAdapter("openai", "OpenAI", "https://api.openai.com/v1", "https://platform.openai.com/docs"),
    "anthropic": AnthropicAdapter(),
    "gemini": GeminiAdapter(),
    "groq": OpenAICompatibleAdapter("groq", "Groq", "https://api.groq.com/openai/v1", "https://console.groq.com/docs"),
    "xai": OpenAICompatibleAdapter("xai", "xAI Grok", "https://api.x.ai/v1", "https://docs.x.ai/"),
    "openrouter": OpenAICompatibleAdapter("openrouter", "OpenRouter", "https://openrouter.ai/api/v1", "https://openrouter.ai/docs"),
    "mistral": OpenAICompatibleAdapter("mistral", "Mistral", "https://api.mistral.ai/v1", "https://docs.mistral.ai/"),
    "huggingface": HuggingFaceAdapter(),
    "ollama": OllamaAdapter(),
    "custom": OpenAICompatibleAdapter("custom", "Custom OpenAI-Compatible", "https://api.openai.com/v1", "", requires_api_key=False),
}


def get_provider(provider_id: str) -> BaseProviderAdapter:
    adapter = PROVIDER_REGISTRY.get(provider_id.lower())
    if not adapter:
        raise ValueError(f"Unsupported provider '{provider_id}'.")
    return adapter
