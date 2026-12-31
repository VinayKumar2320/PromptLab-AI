# PromptLab AI Deployment Guide

## Option 1: Single-Container Docker (Recommended for Hugging Face Spaces / Render / Local)

PromptLab AI ships with a multi-stage `Dockerfile` that builds the React SPA and serves both the static frontend and FastAPI API from one container on port `7860`:

```bash
docker compose up --build
```

Open `http://localhost:8000` (API docs at `http://localhost:8000/api/docs`).

## Option 2: Cloudflare Pages / Vercel (Frontend) + Render / HF Spaces (Backend)

- **Frontend:**
  - Build command: `cd frontend && npm ci && npm run build`
  - Output directory: `frontend/dist`
  - Environment variable: `VITE_API_BASE_URL=https://<your-backend-url>`
- **Backend:**
  - Start command: `uvicorn backend.app.main:app --host 0.0.0.0 --port $PORT`
  - Environment variables:
    - `APP_ENV=production`
    - `SSRF_BLOCK_PRIVATE_IPS=true`
    - `ALLOW_LOCAL_OLLAMA=false`
    - `LOG_CONTENT=false`
    - `CORS_ORIGINS=https://<your-frontend-domain>`

## Health Verification

Always verify both HTTP status and JSON schema (never accept an HTML SPA fallback as healthy):

```bash
curl -fsS https://<your-backend-url>/api/v1/health | grep '"status":"ok"'
```

## Local Ollama on Apple Silicon (M1 Pro 16 GB RAM)

```bash
brew install ollama
ollama serve
ollama pull llama3.2:3b   # ~2 GB download; smooth on 16 GB unified memory
```

Set `ALLOW_LOCAL_OLLAMA=true` and `OLLAMA_MAX_CONCURRENCY=2` in `.env` when running locally.
