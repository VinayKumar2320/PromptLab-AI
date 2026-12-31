"""Engine 11: Privacy-First, OpenTelemetry-Compatible Observability Service."""

from __future__ import annotations

import time
import uuid
from typing import Any

from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.core.security import redact_secrets
from backend.app.models.entities import RequestTrace


class TraceBuilder:
    """Builds OpenTelemetry-style spans across request lifecycle stages."""

    def __init__(self, endpoint: str, method: str, session_id: str) -> None:
        self.trace_id = uuid.uuid4().hex
        self.endpoint = endpoint
        self.method = method
        self.session_id = session_id
        self.started_at = time.perf_counter()
        self.spans: list[dict[str, Any]] = []

    def add_span(self, stage: str, duration_ms: float, status: str = "ok", attributes: dict[str, Any] | None = None) -> None:
        safe_attrs: dict[str, Any] = {}
        for k, v in (attributes or {}).items():
            safe_attrs[k] = redact_secrets(v) if isinstance(v, str) else v
        self.spans.append({
            "span_id": uuid.uuid4().hex[:16],
            "trace_id": self.trace_id,
            "name": stage,
            "duration_ms": round(max(0.0, duration_ms), 2),
            "status": status,
            "attributes": safe_attrs,
        })

    def persist(
        self,
        db: Session,
        *,
        provider: str = "internal",
        model_id: str = "deterministic",
        prompt_version_id: str | None = None,
        status_code: int = 200,
        ttft_ms: float | None = None,
        input_tokens: int = 0,
        output_tokens: int = 0,
        cost_usd: float = 0.0,
        cache_hit: bool = False,
        retry_count: int = 0,
        error_category: str | None = None,
        routing_summary: str | None = None,
        evaluation_score: float | None = None,
        raw_payload: dict[str, Any] | None = None,
        allow_content_logging: bool = False,
    ) -> RequestTrace:
        settings = get_settings()
        total_ms = round((time.perf_counter() - self.started_at) * 1000, 2)
        should_log = settings.log_content or allow_content_logging
        stored_payload = None
        if should_log and raw_payload:
            stored_payload = {
                k: redact_secrets(v) if isinstance(v, str) else v
                for k, v in raw_payload.items()
            }

        if not self.spans:
            self.add_span("request_received", 0.2)
            self.add_span("response", total_ms)

        record = RequestTrace(
            trace_id=self.trace_id,
            session_id=self.session_id,
            endpoint=self.endpoint,
            method=self.method,
            provider=provider,
            model_id=model_id,
            prompt_version_id=prompt_version_id,
            status_code=status_code,
            duration_ms=total_ms,
            ttft_ms=ttft_ms,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_usd=cost_usd,
            cache_hit=cache_hit,
            retry_count=retry_count,
            error_category=error_category,
            routing_summary=redact_secrets(routing_summary) if routing_summary else None,
            evaluation_score=evaluation_score,
            content_logged=should_log,
            redacted_payload=stored_payload,
            spans_json=self.spans,
        )
        db.add(record)
        db.commit()
        db.refresh(record)
        return record
