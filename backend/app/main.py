from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.app.api.core_routes import router as core_router
from backend.app.api.datasets_routes import router as datasets_router
from backend.app.api.eval_exp_routes import router as eval_exp_router
from backend.app.api.infra_routes import router as infra_router
from backend.app.api.playground_routes import router as playground_router
from backend.app.api.prompts_routes import router as prompts_router
from backend.app.api.v11_routes import router as v11_router
from backend.app.core.config import get_settings
from backend.app.core.database import SessionLocal, init_db
from backend.app.core.security import redact_secrets
from backend.app.repositories.seed import seed_builtin_data

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    init_db()
    db = SessionLocal()
    try:
        seed_builtin_data(db)
    finally:
        db.close()
    yield


app = FastAPI(
    title="PromptLab AI API",
    description="LLM Evaluation, Optimization & Reliability Engineering Platform",
    version=settings.app_version,
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Request-Id"],
)


@app.middleware("http")
async def security_and_size_middleware(request: Request, call_next) -> Response:
    max_bytes = settings.max_request_size_mb * 1024 * 1024
    content_length = request.headers.get("content-length")
    if content_length and content_length.isdigit() and int(content_length) > max_bytes:
        return JSONResponse(
            status_code=413,
            content={"detail": f"Request body exceeds {settings.max_request_size_mb} MB limit."},
        )

    response: Response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
    return response


@app.exception_handler(Exception)
async def global_exception_handler(_request: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(
        status_code=500,
        content={"detail": redact_secrets(f"Internal server error: {type(exc).__name__}")},
    )


app.include_router(core_router)
app.include_router(prompts_router)
app.include_router(playground_router)
app.include_router(datasets_router)
app.include_router(eval_exp_router)
app.include_router(infra_router)
app.include_router(v11_router)

# Serve built React SPA when STATIC_DIR is configured (e.g., Docker / single-container deployment)
static_dir = Path(settings.static_dir) if settings.static_dir else None
if static_dir and static_dir.is_dir():
    assets_dir = static_dir / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_spa(full_path: str):
        if full_path.startswith("api/") or full_path.startswith("v1/"):
            return JSONResponse(status_code=404, content={"detail": "API route not found."})
        candidate = (static_dir / full_path).resolve()
        if str(candidate).startswith(str(static_dir.resolve())) and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(static_dir / "index.html")
