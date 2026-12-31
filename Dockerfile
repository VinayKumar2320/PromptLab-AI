# Multi-stage Dockerfile for PromptLab AI
# Stage 1: Build React SPA
FROM node:22-alpine AS frontend-builder
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY shared/ /app/shared/
COPY frontend/ ./
RUN npm run build

# Stage 2: FastAPI Backend serving API + Static Frontend
FROM python:3.12-slim AS runtime
WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    APP_ENV=production \
    STATIC_DIR=/app/frontend/dist \
    DATABASE_URL=sqlite:////app/data/promptlab.db \
    SSRF_BLOCK_PRIVATE_IPS=true \
    ALLOW_LOCAL_OLLAMA=false \
    LOG_CONTENT=false

RUN apt-get update && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/* \
    && useradd -m -u 10001 appuser \
    && mkdir -p /app/data && chown -R appuser:appuser /app/data

COPY pyproject.toml README.md LICENSE ./
COPY backend/ ./backend/
COPY sdk/ ./sdk/
COPY cli/ ./cli/
COPY shared/ ./shared/
COPY benchmarks/ ./benchmarks/
COPY --from=frontend-builder /app/frontend/dist ./frontend/dist

RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -e .

USER appuser
EXPOSE 7860

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD curl -fsS http://127.0.0.1:7860/api/v1/health | grep -q '"status":"ok"' || exit 1

CMD ["uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "7860"]
