# Optional Free Backend Deployment Guide (v1.1.0)

GitHub Pages (`https://vinaykumar2320.github.io/PromptLab-AI/`) works **100% standalone at \$0/month**.
When you want live BYOK inference (Gemini, Groq, OpenRouter, OpenAI, Anthropic, Grok) from the public web app, deploy the optional FastAPI backend using **Render Free Tier** (no credit card required):

## Option A — Render Free Docker Blueprint (Recommended Free Tier)

1. Go to [https://dashboard.render.com/blueprints](https://dashboard.render.com/blueprints) and sign in with GitHub.
2. Select repository **`VinayKumar2320/PromptLab-AI`**.
3. Render automatically reads [render.yaml](../../render.yaml) (`plan: free`, `PUBLIC_DEMO_MODE=true`, `ALLOW_LOCAL_OLLAMA=false`, `SSRF_BLOCK_PRIVATE_IPS=true`, `LOG_CONTENT=false`, CORS locked to `https://vinaykumar2320.github.io`).
4. Click **Apply**. Once healthy, verify:
   ```bash
   curl -fsS https://<your-service>.onrender.com/api/v1/health
   ```
5. Paste `https://<your-service>.onrender.com` into **Settings → Optional FastAPI Backend Connection** (or rebuild Pages with `VITE_API_BASE_URL`).

**Free-tier trade-off:** Spins down after 15 minutes idle (~50–60s cold start). The frontend handles cold starts gracefully and falls back to standalone browser mode automatically while waking up.

## Option B — Hugging Face Spaces (If Eligible)

As verified in Dec 2026, creating *new* Docker SDK Spaces on Hugging Face requires a PRO plan (\$9/mo) on standard accounts, whereas static Spaces remain free. If you have an eligible existing/grandfathered Space or PRO account, use the existing `Dockerfile` (port `7860`) with `PUBLIC_DEMO_MODE=true`, `ALLOW_LOCAL_OLLAMA=false`, and `CORS_ORIGINS=https://vinaykumar2320.github.io`.

## Option C — Local Full-Stack + Ollama (Apple Silicon M1 Pro 16 GB)

```bash
make dev   # Starts FastAPI on :8000 and Vite on :5173 with local Ollama enabled
```
