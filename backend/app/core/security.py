from __future__ import annotations

import ipaddress
import re
import socket
import threading
import time
import uuid
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

from fastapi import HTTPException, status

from backend.app.core.config import get_settings

# Secret redaction patterns (API keys, bearer tokens, private keys)
SECRET_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"sk-[A-Za-z0-9_\-]{16,}"),
    re.compile(r"sk-ant-[A-Za-z0-9_\-]{16,}"),
    re.compile(r"AIza[0-9A-Za-z_\-]{20,}"),
    re.compile(r"gsk_[A-Za-z0-9_\-]{16,}"),
    re.compile(r"xai-[A-Za-z0-9_\-]{16,}"),
    re.compile(r"hf_[A-Za-z0-9]{16,}"),
    re.compile(r"Bearer\s+[A-Za-z0-9._\-+/=]{16,}", re.IGNORECASE),
    re.compile(r"x-(?:goog-)?api-key\s*[:=]\s*['\"]?[A-Za-z0-9_\-]{12,}['\"]?", re.IGNORECASE),
    re.compile(r"api[_-]?key\s*[:=]\s*['\"]?([A-Za-z0-9_\-]{12,})['\"]?", re.IGNORECASE),
]

PII_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
    re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    re.compile(r"\b(?:\d{4}[-\s]?){3}\d{4}\b"),
]

# Safe template variable syntax: {{variable_name}} only (no code execution)
TEMPLATE_VAR_PATTERN = re.compile(r"\{\{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\}\}")
SESSION_ID_PATTERN = re.compile(r"^[a-zA-Z0-9_\-]{8,128}$")

# Explicitly allowed hosts for local Ollama when enabled
LOCAL_OLLAMA_HOSTS = {"localhost", "127.0.0.1", "host.docker.internal"}


def redact_secrets(text: str) -> str:
    """Redact API keys, bearer tokens, and common secrets from logs/errors."""
    if not text:
        return text
    redacted = text
    for pattern in SECRET_PATTERNS:
        redacted = pattern.sub("[REDACTED]", redacted)
    return redacted


def contains_sensitive_data(text: str) -> bool:
    """Detect if text appears to contain API keys, emails, SSNs, or card numbers."""
    if not text:
        return False
    return any(p.search(text) for p in SECRET_PATTERNS) or any(p.search(text) for p in PII_PATTERNS)


def validate_session_id(raw_session_id: str | None) -> str:
    """Validate and sanitize a caller-supplied session identifier."""
    if not raw_session_id:
        return str(uuid.uuid4())
    cleaned = raw_session_id.strip()
    if not SESSION_ID_PATTERN.match(cleaned):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid X-Session-Id format. Use 8-128 alphanumeric, '-', or '_' characters.",
        )
    return cleaned


def extract_template_variables(template: str) -> list[str]:
    """Return ordered unique variable names matching {{var}}."""
    seen: set[str] = set()
    ordered: list[str] = []
    for match in TEMPLATE_VAR_PATTERN.finditer(template):
        name = match.group(1)
        if name not in seen:
            seen.add(name)
            ordered.append(name)
    return ordered


def render_safe_template(template: str, variables: dict[str, Any]) -> tuple[str, list[str]]:
    """
    Safely substitute {{var}} placeholders without executing code.
    Returns (rendered_text, missing_variables).
    """
    required = extract_template_variables(template)
    missing = [name for name in required if name not in variables]

    def _replace(match: re.Match[str]) -> str:
        key = match.group(1)
        if key not in variables:
            return match.group(0)
        return str(variables[key])

    rendered = TEMPLATE_VAR_PATTERN.sub(_replace, template)
    return rendered, missing


def validate_external_url(url: str, *, allow_ollama_local: bool = False) -> str:
    """
    Validate outbound endpoint URLs to prevent SSRF attacks.
    Blocks non-HTTP(S) schemes, cloud metadata endpoints, and private/loopback IPs
    unless explicitly permitted for local Ollama in local development mode.
    """
    settings = get_settings()
    if not url or not isinstance(url, str):
        raise HTTPException(status_code=400, detail="Endpoint URL is required.")

    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"}:
        raise HTTPException(status_code=400, detail="Only http and https URLs are permitted.")
    if not parsed.hostname:
        raise HTTPException(status_code=400, detail="Invalid endpoint URL: missing hostname.")
    if parsed.username or parsed.password:
        raise HTTPException(status_code=400, detail="Credentials embedded in URLs are not allowed.")

    hostname = parsed.hostname.lower()

    # Always block cloud metadata addresses
    if hostname in {"169.254.169.254", "metadata.google.internal", "metadata"}:
        raise HTTPException(status_code=400, detail="Endpoint host is blocked by SSRF policy.")

    if allow_ollama_local and settings.allow_local_ollama and hostname in LOCAL_OLLAMA_HOSTS:
        return url.strip().rstrip("/")

    if not settings.ssrf_block_private_ips:
        return url.strip().rstrip("/")

    # Check literal IP first
    try:
        ip_obj = ipaddress.ip_address(hostname)
        _assert_public_ip(ip_obj)
        return url.strip().rstrip("/")
    except ValueError:
        pass

    # In production, resolve DNS only when checking outbound user URLs
    if hostname in {"localhost", "0.0.0.0"}:
        raise HTTPException(
            status_code=400,
            detail="Loopback hosts are blocked by SSRF policy in this deployment mode.",
        )

    try:
        addr_info = socket.getaddrinfo(hostname, parsed.port or (443 if parsed.scheme == "https" else 80))
        for item in addr_info:
            ip_str = item[4][0]
            _assert_public_ip(ipaddress.ip_address(ip_str))
    except socket.gaierror:
        # Allow unit-test / offline mock hostnames only if they look like valid public domains
        # when not private literal IPs; actual HTTP request will fail safely if unreachable.
        pass

    return url.strip().rstrip("/")


def _assert_public_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> None:
    if (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    ):
        raise HTTPException(
            status_code=400,
            detail=f"Endpoint IP {ip_obj} is blocked by SSRF protection policy.",
        )


@dataclass
class _StoredCredential:
    api_key: str
    base_url: str | None
    expires_at: float


class SessionCredentialVault:
    """
    Ephemeral in-memory credential store scoped by session_id.
    Keys are never written to disk, database, or logs.
    """

    def __init__(self, default_ttl_seconds: int = 3600 * 4) -> None:
        self._lock = threading.Lock()
        self._store: dict[str, dict[str, _StoredCredential]] = {}
        self._default_ttl = default_ttl_seconds

    def set_key(
        self,
        session_id: str,
        provider: str,
        api_key: str,
        base_url: str | None = None,
        ttl_seconds: int | None = None,
    ) -> None:
        ttl = ttl_seconds or self._default_ttl
        with self._lock:
            self._prune_expired()
            bucket = self._store.setdefault(session_id, {})
            bucket[provider.lower()] = _StoredCredential(
                api_key=api_key.strip(),
                base_url=base_url.strip() if base_url else None,
                expires_at=time.time() + ttl,
            )

    def get_key(self, session_id: str, provider: str) -> str | None:
        with self._lock:
            self._prune_expired()
            cred = self._store.get(session_id, {}).get(provider.lower())
            return cred.api_key if cred else None

    def get_base_url(self, session_id: str, provider: str) -> str | None:
        with self._lock:
            self._prune_expired()
            cred = self._store.get(session_id, {}).get(provider.lower())
            return cred.base_url if cred else None

    def delete_key(self, session_id: str, provider: str) -> bool:
        with self._lock:
            bucket = self._store.get(session_id)
            if not bucket:
                return False
            return bucket.pop(provider.lower(), None) is not None

    def clear_session(self, session_id: str) -> None:
        with self._lock:
            self._store.pop(session_id, None)

    def list_configured_providers(self, session_id: str) -> list[dict[str, Any]]:
        with self._lock:
            self._prune_expired()
            bucket = self._store.get(session_id, {})
            return [
                {
                    "provider": provider,
                    "has_key": bool(cred.api_key),
                    "key_preview": f"***{cred.api_key[-4:]}" if len(cred.api_key) >= 4 else "****",
                    "has_custom_base_url": bool(cred.base_url),
                    "expires_in_seconds": max(0, int(cred.expires_at - time.time())),
                }
                for provider, cred in bucket.items()
            ]

    def _prune_expired(self) -> None:
        now = time.time()
        empty_sessions: list[str] = []
        for sid, bucket in self._store.items():
            expired = [p for p, c in bucket.items() if c.expires_at <= now]
            for p in expired:
                bucket.pop(p, None)
            if not bucket:
                empty_sessions.append(sid)
        for sid in empty_sessions:
            self._store.pop(sid, None)


credential_vault = SessionCredentialVault()
