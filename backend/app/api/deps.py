from __future__ import annotations

from datetime import UTC, datetime

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.core.database import get_db
from backend.app.core.rate_limiter import SlidingWindowRateLimiter
from backend.app.core.security import validate_session_id
from backend.app.models.entities import UserSession

rate_limiter = SlidingWindowRateLimiter(
    max_requests=get_settings().rate_limit_requests_per_minute,
    window_seconds=60,
)


def get_session_id(
    request: Request,
    x_session_id: str | None = Header(default=None, alias="X-Session-Id"),
) -> str:
    """Resolve and validate session ID, applying per-session rate limiting."""
    sid = validate_session_id(x_session_id or request.cookies.get("promptlab_session"))
    allowed, _remaining = rate_limiter.allow(sid)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded for this session. Please retry shortly.",
        )
    return sid


def get_or_create_session(
    session_id: str = Depends(get_session_id),
    db: Session = Depends(get_db),
) -> UserSession:
    sess = db.get(UserSession, session_id)
    if not sess:
        settings = get_settings()
        sess = UserSession(
            id=session_id,
            execution_mode=settings.default_execution_mode,
            max_concurrency=settings.default_max_concurrency,
            request_timeout_seconds=settings.default_request_timeout_seconds,
            max_tokens=settings.default_max_tokens,
            budget_limit_usd=settings.default_session_budget_usd,
            log_content=settings.log_content,
            enable_semantic_cache=settings.enable_semantic_cache_default,
        )
        db.add(sess)
        db.commit()
        db.refresh(sess)
    else:
        sess.last_seen_at = datetime.now(UTC)
        db.commit()
    return sess
