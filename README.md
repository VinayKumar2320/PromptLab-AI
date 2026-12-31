# PromptLab AI

**Test smarter prompts. Build reliable AI. Optimize every inference.**

[![Live Demo](https://img.shields.io/badge/Live%20Demo-GitHub%20Pages-6366f1?style=flat-square&logo=github)](https://vinaykumar2320.github.io/PromptLab-AI/)
[![CI](https://github.com/VinayKumar2320/PromptLab-AI/actions/workflows/ci.yml/badge.svg)](https://github.com/VinayKumar2320/PromptLab-AI/actions/workflows/ci.yml)
[![Deploy Pages](https://github.com/VinayKumar2320/PromptLab-AI/actions/workflows/deploy-pages.yml/badge.svg)](https://github.com/VinayKumar2320/PromptLab-AI/actions/workflows/deploy-pages.yml)
![Coverage](https://img.shields.io/badge/Backend%20Coverage-85%25-10b981?style=flat-square)
![Version](https://img.shields.io/badge/Release-v1.1.0-violet?style=flat-square)
![License: MIT](https://img.shields.io/badge/License-MIT-blue?style=flat-square)

**[Launch Live Demo → https://vinaykumar2320.github.io/PromptLab-AI/](https://vinaykumar2320.github.io/PromptLab-AI/)** *(Zero login · Zero API key · Runs standalone in your browser at \$0/month)*

---

## Product Screenshots

| Landing & Live Preview | Prompt Doctor (Monaco Inline Highlights) |
|---|---|
| ![Landing Page](assets/screenshots/01-landing.png) | ![Prompt Doctor](assets/screenshots/03-prompt-doctor.png) |

| Prompt Optimizer (Pareto Front) | Mobile Dashboard (Responsive) |
|---|---|
| ![Prompt Optimizer](assets/screenshots/04-optimizer.png) | ![Mobile Dashboard](assets/screenshots/08-mobile-dashboard.png) |

---

## What's New in v1.1.0

- **Visible Execution Mode Selector:** Switch clearly between `Instant Demo (No API Key)`, `Live AI (BYOK Key)`, `Free-Tier AI`, and `Local Ollama`.
- **Optional LLM-as-Judge Evaluator:** Configurable rubric scoring (`instruction_adherence`, `factual_consistency`, `relevance`, `completeness`, `coherence`, `hallucination_risk`), pairwise comparison, and explicit bias disclosures (`POST /api/v1/evaluations/judge`).
- **Optional Dense Embedding Similarity:** Uses local Ollama `nomic-embed-text` (`768-d`), Gemini, or OpenAI embeddings with automatic zero-download TF-IDF fallback (`POST /api/v1/evaluations/semantic`).
- **Genuine Live LLM Prompt Optimizer:** Evaluates baseline on dev + held-out test splits, feeds dev failures to the LLM to propose candidates, validates on held-out test, and never fabricates improvement (`POST /api/v1/prompts/optimize/live`).
- **Public Backend Hardening:** `PUBLIC_DEMO_MODE=true` disables custom arbitrary endpoints and remote Ollama access, enforces GitHub Pages CORS origins, and exposes `GET /api/v1/runtime/status`.
- **Free Backend Blueprint:** Ready-to-deploy [render.yaml](render.yaml) (750 free hrs/mo, no credit card) + [FREE_BACKEND_OPTIONS.md](docs/deployment/FREE_BACKEND_OPTIONS.md).

---

## Genuine Live LLM Benchmarks (v1.1.0)

Executed locally against dynamically discovered **`gemini/gemini-3.5-flash-lite`** (40 models discovered via Gemini API; note Google's API itself reported `gemini-2.5-flash` deprecated for new users!) and local Ollama **`nomic-embed-text`** + **`qwen3:8b`**. Raw artifact: [live_llm_v11.json](benchmarks/results/live_llm_v11.json).

| Live Experiment | Result | Provenance |
|---|---|---|
| **Email Classification (5 cases)** | **100% pass rate** (`5/5`, P50 `1,866.76 ms`, P95 `2,867.40 ms`, `258` in / `7` out tokens) | `live_inference` (`gemini/gemini-3.5-flash-lite`) |
| **JSON Schema Validation** | **PASS (`1.0`)** in `486.76 ms` | `live_inference` + deterministic JSON Schema |
| **Dense Embeddings Similarity** | **`0.7709` cosine** (`768-d` vector) | `ollama/nomic-embed-text` (local M1 Pro) |
| **LLM-as-Judge (6-criterion rubric)** | **`1.0`** overall (`599.92 ms`, `362` in / `138` out tokens) | `llm_as_judge` (`gemini/gemini-3.5-flash-lite`) |
| **Live Optimization (3 dev / 2 test)** | Dev **`0.00 → 1.00` (`+1.00`)**, Held-out test **`0.00 → 0.00` (`+0.00`)** | `live_llm_evaluation` (**demonstrates real overfitting guard!**) |

> **Why did held-out test stay `0.00`?** The optimizer saw only dev labels (`billing`, `technical_support`, `security`) and rewrote the prompt with `general` instead of `sales` — empirically proving why PromptLab AI enforces separate development and held-out test datasets!

---

## Deterministic Infrastructure Benchmarks (Apple Silicon arm64)

| Workload | Python Backend (`3.12.16`) | Browser TS Engine (Node `v26.0.0` V8) |
|---|---|---|
| **Prompt Doctor (200 iter)** | P50 **0.206 ms** · **4,538 ops/s** | P50 **0.052 ms** · **12,598 ops/s** |
| **Eval Engine (1,000 cases)** | **37.49 ms** (**26,675 cases/s**) | **10.82 ms** (**92,404 cases/s**) |
| **Router Decision (200 iter)** | P50 **0.049 ms** (cache hit **0.003 ms**) | P50 **0.018 ms** |
| **Beam Search Optimizer (3 iter)** | **8.23 ms** (`0.8133` → `0.8133`) | **4.48 ms** (`0.8133` → `0.8133`) |

---

## Dual-Runtime Feature Availability Matrix

| Feature | GitHub Pages (Standalone) | Optional Remote Backend (`render.yaml`) | Local Full-Stack (`make dev`) |
|---|---|---|---|
| Prompt Doctor (16 rules + Monaco) | Live in browser | Live on backend | Live on backend |
| Prompt Optimizer (heuristic / beam / evo) | Live proxy | Live proxy + BYOK live opt | Live proxy + BYOK + Ollama |
| Evaluation Engine (Det + TF-IDF) | Live in browser | Live + optional LLM judge | Live + dense Ollama + judge |
| Datasets (10 MIT datasets, CSV/JSON/JSONL) | Live (IndexedDB) | Live (SQLite/PostgreSQL) | Live (SQLite/PostgreSQL) |
| Benchmarks & CSV/JSON/HTML export | Recorded + live calc | Recorded + async runner | Recorded + async runner |
| Model Router (6 strategies, cache, PII) | Simulated + cache | Live gateway | Live gateway |
| Reliability Lab (13 AgentGuard checks) | Live sandbox | Live sandbox | Live sandbox |
| Live BYOK API keys | Disabled (security) | Ephemeral session memory | Ephemeral session memory |
| Custom endpoints / Local Ollama | Disabled | **Disabled** (`PUBLIC_DEMO_MODE`) | **Enabled** |

```mermaid
flowchart TD
    UI["React + TypeScript + Monaco + Recharts (HashRouter)"]
    UI -->|Standalone default| BR["Browser Engines (TS + IndexedDB)"]
    UI -->|Optional HTTPS URL| API["FastAPI Gateway (/api/v1 & /v1/chat/completions)"]
    API --> ENG["Doctor | Optimizer | Live Opt | Eval | LLM Judge | Embeddings | Router | Reliability"]
    ENG --> PROV["Gemini · OpenAI · Anthropic · Groq · Grok · OpenRouter · Mistral · HF · Ollama"]
    API --> DB["SQLite WAL / PostgreSQL + OTel-Compatible Traces"]
```

---

## Quick Start

```bash
# Local full-stack (zero API keys needed)
make setup && make dev

# Single-container Docker
docker compose up --build

# CLI & CI regression gate
promptlab analyze prompt.txt --task classification
promptlab evaluate --config examples/promptlab.yaml
promptlab regression --baseline baseline.json --candidate candidate.json
```

## Security & Privacy

See [docs/security/THREAT_MODEL.md](docs/security/THREAT_MODEL.md). API keys are never committed, bundled in `VITE_` vars, or stored in browser storage. Content logging is OFF by default (`LOG_CONTENT=false`). Public deployments set `PUBLIC_DEMO_MODE=true` to disable custom endpoints and local Ollama access.

## License

MIT — see [LICENSE](LICENSE).
