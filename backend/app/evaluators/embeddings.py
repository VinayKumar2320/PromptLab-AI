"""Optional dense embedding semantic similarity engine.

Order of preference when explicitly requested:
1. Local Ollama embeddings (`nomic-embed-text`) if `ALLOW_LOCAL_OLLAMA=true` and reachable.
2. Live provider embeddings (Gemini `text-embedding-004` or OpenAI `text-embedding-3-small`) when key supplied.
3. Zero-download deterministic TF-IDF cosine similarity fallback (always labeled honestly).
"""

from __future__ import annotations

from typing import Any

import httpx
import numpy as np

from backend.app.core.config import get_settings
from backend.app.core.security import redact_secrets
from backend.app.evaluators.engine import tfidf_cosine_similarity


def _cosine(vec_a: list[float], vec_b: list[float]) -> float:
    va = np.array(vec_a, dtype=np.float64)
    vb = np.array(vec_b, dtype=np.float64)
    denom = float(np.linalg.norm(va) * np.linalg.norm(vb))
    if denom == 0.0:
        return 0.0
    return float(np.clip(np.dot(va, vb) / denom, 0.0, 1.0))


async def _embed_ollama(text: str, model: str = "nomic-embed-text") -> list[float] | None:
    settings = get_settings()
    if not settings.allow_local_ollama or settings.public_demo_mode:
        return None
    base = settings.ollama_base_url.rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            r = await client.post(f"{base}/api/embeddings", json={"model": model, "prompt": text})
        if r.status_code != 200:
            return None
        emb = r.json().get("embedding")
        return emb if isinstance(emb, list) and emb else None
    except Exception:
        return None


async def _embed_gemini(text: str, api_key: str, model: str = "text-embedding-004") -> list[float] | None:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:embedContent"
    payload = {"model": f"models/{model}", "content": {"parts": [{"text": text}]}}
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            r = await client.post(url, headers={"x-goog-api-key": api_key}, json=payload)
        if r.status_code != 200:
            return None
        vals = r.json().get("embedding", {}).get("values")
        return vals if isinstance(vals, list) and vals else None
    except Exception:
        return None


async def _embed_openai(text: str, api_key: str, model: str = "text-embedding-3-small") -> list[float] | None:
    url = "https://api.openai.com/v1/embeddings"
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            r = await client.post(
                url,
                headers={"Authorization": f"Bearer {api_key}"},
                json={"model": model, "input": text},
            )
        if r.status_code != 200:
            return None
        data = r.json().get("data", [])
        emb = data[0].get("embedding") if data else None
        return emb if isinstance(emb, list) and emb else None
    except Exception:
        return None


async def compute_semantic_similarity(
    text_a: str,
    text_b: str,
    *,
    preferred_backend: str = "auto",  # auto | ollama | gemini | openai | tfidf
    api_key: str | None = None,
    model: str | None = None,
) -> dict[str, Any]:
    """Compute semantic similarity using dense embeddings when available, else honest TF-IDF fallback."""
    backend = preferred_backend.lower()
    errors: list[str] = []

    if backend in {"auto", "ollama"}:
        m = model or "nomic-embed-text"
        va = await _embed_ollama(text_a, m)
        vb = await _embed_ollama(text_b, m)
        if va and vb:
            sim = _cosine(va, vb)
            return {
                "similarity": round(sim, 4),
                "embedding_backend": f"ollama/{m}",
                "is_dense_embedding": True,
                "dimensions": len(va),
                "passed": sim >= 0.65,
                "explanation": f"Dense cosine similarity ({len(va)}-d) via local Ollama model '{m}'.",
            }
        if backend == "ollama":
            errors.append("Local Ollama embeddings unavailable.")

    if backend in {"auto", "gemini"} and api_key:
        m = model or "text-embedding-004"
        va = await _embed_gemini(text_a, api_key, m)
        vb = await _embed_gemini(text_b, api_key, m)
        if va and vb:
            sim = _cosine(va, vb)
            return {
                "similarity": round(sim, 4),
                "embedding_backend": f"gemini/{m}",
                "is_dense_embedding": True,
                "dimensions": len(va),
                "passed": sim >= 0.65,
                "explanation": f"Dense cosine similarity ({len(va)}-d) via Gemini '{m}'.",
            }
        if backend == "gemini":
            errors.append("Gemini embedding API call failed.")

    if backend in {"auto", "openai"} and api_key:
        m = model or "text-embedding-3-small"
        va = await _embed_openai(text_a, api_key, m)
        vb = await _embed_openai(text_b, api_key, m)
        if va and vb:
            sim = _cosine(va, vb)
            return {
                "similarity": round(sim, 4),
                "embedding_backend": f"openai/{m}",
                "is_dense_embedding": True,
                "dimensions": len(va),
                "passed": sim >= 0.65,
                "explanation": f"Dense cosine similarity ({len(va)}-d) via OpenAI '{m}'.",
            }
        if backend == "openai":
            errors.append("OpenAI embedding API call failed.")

    # Honest fallback: zero-download deterministic TF-IDF cosine similarity
    sim = tfidf_cosine_similarity(text_a, text_b)
    return {
        "similarity": round(sim, 4),
        "embedding_backend": "tfidf_fallback",
        "is_dense_embedding": False,
        "dimensions": None,
        "passed": sim >= 0.45,
        "explanation": (
            "Zero-download TF-IDF word/bigram cosine similarity (deterministic fallback; "
            "dense embeddings require Ollama nomic-embed-text or a provider API key)."
        ),
        "notes": [redact_secrets(e) for e in errors] if errors else [],
    }
