from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.api.deps import get_or_create_session
from backend.app.core.config import get_settings
from backend.app.core.database import get_db
from backend.app.core.security import credential_vault, redact_secrets, validate_external_url
from backend.app.models.entities import UserSession
from backend.app.providers.adapters import PROVIDER_REGISTRY, REFERENCE_MODELS, get_provider
from backend.app.routing.router import model_router

router = APIRouter(prefix="/api/v1", tags=["core"])


class ProviderTestRequest(BaseModel):
    provider: str
    api_key: str | None = None
    base_url: str | None = None


class SaveCredentialRequest(BaseModel):
    provider: str
    api_key: str = Field(..., min_length=4, max_length=512)
    base_url: str | None = None


class UpdateSettingsRequest(BaseModel):
    execution_mode: str | None = None
    default_provider: str | None = None
    default_model: str | None = None
    fallback_model: str | None = None
    max_concurrency: int | None = Field(default=None, ge=1, le=8)
    request_timeout_seconds: float | None = Field(default=None, ge=5, le=180)
    max_tokens: int | None = Field(default=None, ge=64, le=8192)
    budget_limit_usd: float | None = Field(default=None, ge=0.0, le=1000.0)
    log_content: bool | None = None
    enable_semantic_cache: bool | None = None


@router.get("/health")
def health_check() -> dict[str, Any]:
    settings = get_settings()
    return {
        "status": "ok",
        "service": settings.app_name,
        "version": settings.app_version,
        "environment": settings.app_env,
        "timestamp": datetime.now(UTC).isoformat(),
        "ollama_enabled": settings.allow_local_ollama,
        "content_logging_default": settings.log_content,
    }


@router.get("/providers")
def list_providers(
    sess: UserSession = Depends(get_or_create_session),
) -> dict[str, Any]:
    configured = {c["provider"]: c for c in credential_vault.list_configured_providers(sess.id)}
    breakers = model_router.breaker_status()
    settings = get_settings()
    items = []
    for pid, adapter in PROVIDER_REGISTRY.items():
        cred = configured.get(pid)
        items.append({
            "id": pid,
            "display_name": adapter.display_name,
            "requires_api_key": adapter.requires_api_key,
            "supports_discovery": adapter.supports_discovery,
            "default_base_url": adapter.default_base_url,
            "docs_url": adapter.docs_url,
            "has_session_key": bool(cred and cred["has_key"]),
            "key_preview": cred["key_preview"] if cred else None,
            "circuit_breaker": breakers.get(pid, {"state": "closed", "failures": 0}),
            "model_count": len(REFERENCE_MODELS.get(pid, [])),
            "enabled": True if pid != "ollama" else settings.allow_local_ollama,
        })
    return {"providers": items, "execution_mode": sess.execution_mode}


@router.get("/models")
async def list_models(
    provider: str | None = Query(default=None),
    sess: UserSession = Depends(get_or_create_session),
) -> dict[str, Any]:
    targets = [provider.lower()] if provider else list(PROVIDER_REGISTRY.keys())
    all_models: list[dict[str, Any]] = []
    for pid in targets:
        if pid not in PROVIDER_REGISTRY:
            raise HTTPException(status_code=404, detail=f"Unknown provider '{pid}'.")
        adapter = get_provider(pid)
        api_key = credential_vault.get_key(sess.id, pid)
        base_url = credential_vault.get_base_url(sess.id, pid)
        models = await adapter.list_models(api_key=api_key, base_url=base_url)
        all_models.extend(m.to_dict() for m in models)
    return {"models": all_models, "count": len(all_models)}


@router.post("/providers/test")
async def test_provider(
    payload: ProviderTestRequest,
    sess: UserSession = Depends(get_or_create_session),
) -> dict[str, Any]:
    pid = payload.provider.lower()
    if pid not in PROVIDER_REGISTRY:
        raise HTTPException(status_code=404, detail=f"Unknown provider '{pid}'.")
    if payload.base_url:
        validate_external_url(payload.base_url, allow_ollama_local=(pid in {"ollama", "custom"}))
    adapter = get_provider(pid)
    api_key = payload.api_key or credential_vault.get_key(sess.id, pid)
    res = await adapter.health_check(api_key=api_key, base_url=payload.base_url)
    if "error" in res and res["error"]:
        res["error"] = redact_secrets(str(res["error"]))
    res["provider"] = pid
    return res


@router.get("/settings")
def get_settings_view(
    sess: UserSession = Depends(get_or_create_session),
) -> dict[str, Any]:
    settings = get_settings()
    return {
        "session_id": sess.id,
        "execution_mode": sess.execution_mode,
        "default_provider": sess.default_provider,
        "default_model": sess.default_model,
        "fallback_model": sess.fallback_model,
        "max_concurrency": sess.max_concurrency,
        "request_timeout_seconds": sess.request_timeout_seconds,
        "max_tokens": sess.max_tokens,
        "budget_limit_usd": sess.budget_limit_usd,
        "budget_spent_usd": round(sess.budget_spent_usd, 6),
        "log_content": sess.log_content,
        "enable_semantic_cache": sess.enable_semantic_cache,
        "configured_keys": credential_vault.list_configured_providers(sess.id),
        "apple_silicon_profile": {
            "recommended_models": ["llama3.2:3b (4GB RAM)", "qwen2.5:7b (8GB RAM)", "mistral:7b (8GB RAM)"],
            "ollama_keep_alive": settings.ollama_keep_alive,
            "ollama_max_concurrency": settings.ollama_max_concurrency,
            "note": "Avoid auto-downloading >10GB models on 16GB unified memory Macs.",
        },
        "allow_local_ollama": settings.allow_local_ollama,
    }


@router.put("/settings")
def update_settings(
    payload: UpdateSettingsRequest,
    sess: UserSession = Depends(get_or_create_session),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    allowed_modes = {"instant_demo", "free_tier", "byok_live", "local_ollama", "custom_endpoint"}
    if payload.execution_mode is not None:
        if payload.execution_mode not in allowed_modes:
            raise HTTPException(status_code=400, detail="Unsupported execution mode.")
        sess.execution_mode = payload.execution_mode
    for field in (
        "default_provider", "default_model", "fallback_model", "max_concurrency",
        "request_timeout_seconds", "max_tokens", "budget_limit_usd",
        "log_content", "enable_semantic_cache",
    ):
        val = getattr(payload, field)
        if val is not None:
            setattr(sess, field, val)
    db.commit()
    db.refresh(sess)
    return {"status": "updated", "execution_mode": sess.execution_mode}


@router.post("/settings/credentials")
def save_credential(
    payload: SaveCredentialRequest,
    sess: UserSession = Depends(get_or_create_session),
) -> dict[str, Any]:
    settings = get_settings()
    pid = payload.provider.lower()
    if pid not in PROVIDER_REGISTRY or pid == "demo":
        raise HTTPException(status_code=400, detail=f"Invalid provider '{pid}'.")
    if settings.public_demo_mode and pid in {"custom", "ollama"}:
        raise HTTPException(
            status_code=403,
            detail=f"Provider '{pid}' is disabled in public demo deployments for SSRF and network isolation.",
        )
    if payload.base_url:
        if settings.public_demo_mode:
            raise HTTPException(
                status_code=403,
                detail="Custom base URL overrides are disabled on the public backend.",
            )
        validate_external_url(payload.base_url, allow_ollama_local=(pid in {"ollama", "custom"}))
    credential_vault.set_key(sess.id, pid, payload.api_key, base_url=payload.base_url)
    return {
        "status": "stored_in_session_memory",
        "provider": pid,
        "key_preview": f"***{payload.api_key[-4:]}",
        "note": "Key is stored only in ephemeral session memory and never persisted to disk or logs.",
    }


@router.delete("/settings/credentials/{provider}")
def delete_credential(
    provider: str,
    sess: UserSession = Depends(get_or_create_session),
) -> dict[str, Any]:
    removed = credential_vault.delete_key(sess.id, provider.lower())
    return {"status": "removed" if removed else "not_found", "provider": provider.lower()}
