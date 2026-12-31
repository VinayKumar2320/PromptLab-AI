# PromptLab AI

**Test smarter prompts. Build reliable AI. Optimize every inference.**

[![Live Demo](https://img.shields.io/badge/Live%20Demo-GitHub%20Pages-6366f1?style=flat-square&logo=github)](https://vinaykumar2320.github.io/PromptLab-AI/)
[![Live API](https://img.shields.io/badge/Public%20API-Render%20Free-10b981?style=flat-square&logo=render)](https://promptlab-ai-api.onrender.com/api/v1/health)
[![CI](https://github.com/VinayKumar2320/PromptLab-AI/actions/workflows/ci.yml/badge.svg)](https://github.com/VinayKumar2320/PromptLab-AI/actions/workflows/ci.yml)
[![Deploy Pages](https://github.com/VinayKumar2320/PromptLab-AI/actions/workflows/deploy-pages.yml/badge.svg)](https://github.com/VinayKumar2320/PromptLab-AI/actions/workflows/deploy-pages.yml)
![Coverage](https://img.shields.io/badge/Backend%20Coverage-85%25-10b981?style=flat-square)
![Release](https://img.shields.io/badge/Release-v1.2.0-violet?style=flat-square)
![License: MIT](https://img.shields.io/badge/License-MIT-blue?style=flat-square)

- **Live Frontend (GitHub Pages, \$0/mo):** [https://vinaykumar2320.github.io/PromptLab-AI/](https://vinaykumar2320.github.io/PromptLab-AI/)
- **Live FastAPI Backend (Render Free, \$0/mo):** [https://promptlab-ai-api.onrender.com](https://promptlab-ai-api.onrender.com)
- **Interactive OpenAPI Docs:** [https://promptlab-ai-api.onrender.com/api/docs](https://promptlab-ai-api.onrender.com/api/docs)

*Zero login required. Zero API key required for Instant Demo. Auto-discovers the Render backend in the background with non-blocking cold-start handling and automatic standalone browser fallback.*

---

## Product Screenshots

| Landing & Live Preview | Prompt Doctor (Monaco Inline Highlights) |
|---|---|
| ![Landing Page](assets/screenshots/01-landing.png) | ![Prompt Doctor](assets/screenshots/03-prompt-doctor.png) |

| Prompt Optimizer (Pareto Front) | Mobile Dashboard (Responsive) |
|---|---|
| ![Prompt Optimizer](assets/screenshots/04-optimizer.png) | ![Mobile Dashboard](assets/screenshots/08-mobile-dashboard.png) |

---

## Production Architecture (\$0/Month Mandatory Cost)

```mermaid
flowchart TD
    V["Visitor Browser (No Login / No API Key Required)"]
    V --> GH["GitHub Pages Frontend (React + TS + Monaco + Recharts, HashRouter)"]
    GH -->|Default immediate boot| BR["Standalone Browser Engine (TS + IndexedDB)"]
    GH -.->|Non-blocking auto-discovery & fallback| R["Render Free FastAPI API (HTTPS, 512 MB RAM)"]
    R --> SEC["PUBLIC_DEMO_MODE=true · Strict CORS · SSRF Guard · Ephemeral Keys"]
    SEC --> ENG["Doctor | Optimizer | Live Opt | Eval | LLM Judge | Embeddings | Router | Reliability"]
    ENG --> PROV["Gemini · OpenAI · Anthropic · Groq · Grok · OpenRouter · Mistral · HF"]
    R --> DB["SQLite WAL (Ephemeral) + Redacted Traces (LOG_CONTENT=false)"]
```

- **Instant Demo** remains the default mode even when Render is online.
- **Cold-start resilience:** If Render is asleep (~50–60s free-tier wake), the header displays `API WAKING UP…` with bounded retries (`6s`, `20s`, `30s`) while the standalone browser demo stays 100% responsive.
- **Local Ollama** is strictly disabled on the public Render backend (`ALLOW_LOCAL_OLLAMA=false`, HTTP `403`) and available only in local deployments (`make dev`).

---

## Live Production Verification (v1.2.0)

| Check on `https://promptlab-ai-api.onrender.com` | Result |
|---|---|
| Health endpoint (`/api/v1/health`) | **HTTP 200 JSON** — warm latencies `393.3 ms`, `132.6 ms`, `106.4 ms` |
| Runtime flags (`/api/v1/runtime/status`) | **PASS** — `public_demo_mode=true`, `ollama_enabled=false`, `custom_endpoints_enabled=false`, `content_logging_enabled=false` |
| Strict CORS (`Origin: https://vinaykumar2320.github.io`) | **PASS** — exact origin echoed |
| Public block on `custom`, `ollama`, arbitrary `base_url` | **PASS** — HTTP `403` enforced |
| Concurrent session isolation (prompts & BYOK API keys) | **PASS** — zero cross-session leaks |
| Async experiment lifecycle (`202` → `completed`) | **PASS** |
| Dynamic Gemini discovery through Render | **PASS** — `40` live models discovered (`gemini-3.5-flash-lite`) |
| Live BYOK Gemini Playground & LLM-as-Judge through Render | **PASS** — `"READY"` (`2,254.6 ms`), Judge **`1.0`** |
| Ephemeral key deletion | **PASS** — `0` keys remaining after test |

Artifact: [render_live_verification.json](benchmarks/results/render_live_verification.json).

---

## Balanced Live Optimization Experiment (`16` Cases: `8 dev / 4 val / 4 test`)

Measured live on **`gemini/gemini-3.5-flash-lite`** across all 4 balanced labels (`billing`, `technical_support`, `sales`, `security`), with **zero held-out leakage** during candidate generation and selection strictly on dev + validation. Raw artifact: [balanced_live_opt_v12.json](benchmarks/results/balanced_live_opt_v12.json).

| Variant | Dev (`8`) | Val (`4`) | Selection Score (`0.4*dev + 0.6*val`) | Held-Out Test (`4`) | Outcome |
|---|---:|---:|---:|---:|---|
| **Baseline** (`22` tok) | **`1.00`** (`8/8`, P50 `441 ms`) | **`1.00`** (`4/4`) | **`1.00`** | **`0.50`** (`2/4`) | **Retained** |
| **LLM Candidate** (`21` tok) | `0.75` (`6/8`, P50 `1,219 ms`) | `0.50` (`2/4`) | `0.60` | `0.00` (`0/4`, repeated call) | **Rejected** |

> **Key Engineering Insight:** First, selection strictly on dev + validation correctly rejected an inferior LLM rewrite (`0.60` vs `1.00`) instead of blindly deploying it. Second, on reasoning-enabled models (`gemini-3.5-flash-lite`, `qwen3:8b`), tight `max_tokens=48` caps caused silent empty strings when internal thinking consumed the budget — highlighting why production evaluators must detect `output=""` and allocate headroom for reasoning tokens.

Prior live v1.1.0 measurements ([live_llm_v11.json](benchmarks/results/live_llm_v11.json)):
- `gemini/gemini-3.5-flash-lite` classification: **5/5 (`100%`)**, P50 `1,866.76 ms`, JSON Schema **PASS (`1.0`)**, LLM-as-Judge **`1.0`**.
- Local Ollama `nomic-embed-text`: **`0.7709` dense cosine similarity (`768-d`)**.

---

## Feature Availability Matrix

| Feature | GitHub Pages (Standalone) | Public Render Backend (`PUBLIC_DEMO_MODE`) | Local Full-Stack (`make dev`) |
|---|---|---|---|
| Prompt Doctor (16 rules + Monaco highlights) | Live in browser | Live on backend | Live on backend |
| Prompt Optimizer (greedy/beam/evo + Pareto) | Live heuristic proxy | Live proxy + BYOK live opt | Live proxy + BYOK + Ollama |
| Evaluation Engine (Det + TF-IDF cosine) | Live in browser | Live + optional LLM judge | Live + dense Ollama + judge |
| Datasets (10 MIT datasets, CSV/JSON/JSONL) | Live (IndexedDB) | Live (SQLite WAL) | Live (SQLite WAL) |
| Benchmarks & CSV/JSON/HTML export | Recorded + live calc | Recorded + async runner | Recorded + async runner |
| Model Router (6 strategies, cache, PII) | Simulated + cache | Live gateway | Live gateway |
| Reliability Lab (13 AgentGuard checks) | Live sandbox | Live sandbox | Live sandbox |
| Live BYOK keys (Gemini/OpenAI/Anthropic/Groq/etc.) | Uses auto-connected Render | Ephemeral session memory | Ephemeral session memory |
| Arbitrary custom endpoints / Local Ollama | Disabled | **Disabled (`HTTP 403`)** | **Enabled** |

---

## Local Development & CLI

```bash
make setup && make dev     # Backend :8000 + Frontend :5173 (local Ollama enabled)
docker compose up --build  # Single-container production build
promptlab evaluate --config examples/promptlab.yaml
```

## Security & Privacy

See [docs/security/THREAT_MODEL.md](docs/security/THREAT_MODEL.md). Zero secrets are committed or exposed in `VITE_*` variables. Content logging is OFF by default (`LOG_CONTENT=false`).

## License

MIT — see [LICENSE](LICENSE).
