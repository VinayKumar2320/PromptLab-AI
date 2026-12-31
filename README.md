# PromptLab AI

**Test smarter prompts. Build reliable AI. Optimize every inference.**

[![Live Demo](https://img.shields.io/badge/Live%20Demo-GitHub%20Pages-6366f1?style=flat-square&logo=github)](https://vinaykumar2320.github.io/PromptLab-AI/)
[![CI](https://github.com/VinayKumar2320/PromptLab-AI/actions/workflows/ci.yml/badge.svg)](https://github.com/VinayKumar2320/PromptLab-AI/actions/workflows/ci.yml)
[![Deploy Pages](https://github.com/VinayKumar2320/PromptLab-AI/actions/workflows/deploy-pages.yml/badge.svg)](https://github.com/VinayKumar2320/PromptLab-AI/actions/workflows/deploy-pages.yml)
![Coverage](https://img.shields.io/badge/Backend%20Coverage-86%25-10b981?style=flat-square)
![License: MIT](https://img.shields.io/badge/License-MIT-blue?style=flat-square)

**[Launch Live Demo → https://vinaykumar2320.github.io/PromptLab-AI/](https://vinaykumar2320.github.io/PromptLab-AI/)** *(Zero login · Zero API key · Runs standalone in your browser)*

---

## Product Screenshots

| Landing & Live Preview | Prompt Doctor (Monaco Inline Highlights) |
|---|---|
| ![Landing Page](assets/screenshots/01-landing.png) | ![Prompt Doctor](assets/screenshots/03-prompt-doctor.png) |

| Prompt Optimizer (Pareto Front) | Mobile Dashboard (Responsive) |
|---|---|
| ![Prompt Optimizer](assets/screenshots/04-optimizer.png) | ![Mobile Dashboard](assets/screenshots/08-mobile-dashboard.png) |

---

## Dual-Runtime Architecture & Feature Availability

PromptLab AI supports **both** a zero-backend **GitHub Pages Standalone Runtime** (TypeScript + IndexedDB + genuine computed demo bundles) and a full-stack **FastAPI Runtime** (local dev, Docker, or optional remote deployment):

| Feature | GitHub Pages (Standalone) | Local / Docker / Remote FastAPI |
|---|---|---|
| Prompt Doctor (16 deterministic rules + Monaco highlights) | Live in browser | Live on backend |
| Prompt Optimizer (10 strategies, greedy/beam/evo, Pareto) | Live heuristic proxy | Live proxy + live BYOK |
| Evaluation Engine (Det + TF-IDF cosine + rubric proxy) | Live in browser | Live on backend |
| Datasets (10 MIT datasets, CSV/JSON/JSONL import & export) | Live (IndexedDB) | Live (SQLite/PostgreSQL) |
| Benchmarks (recorded multi-model runs + HTML/CSV/JSON export) | Recorded demo + live calc | Recorded + live async runner |
| Model Router (6 strategies, PII privacy boundary, cache) | Simulated policy + cache | Live gateway (`/v1/chat/completions`) |
| Reliability Lab (13 AgentGuard synthetic checks) | Live synthetic sandbox | Live synthetic sandbox |
| Prompt Registry (version diffs + safe `{{var}}` renderer) | Live (IndexedDB) | Live (SQLite/PostgreSQL) |
| Regression Gate Simulator + GitHub Actions snippet | Live in browser | Live + CLI/SDK CI gates |
| Observability Traces (`LOG_CONTENT=false` default) | Browser execution traces | OTel-compatible backend traces |
| Live BYOK API keys (OpenAI/Gemini/Anthropic/Groq/etc.) | Disabled (security) | Enabled (ephemeral memory vault) |
| Local Ollama (Apple Silicon M1 Pro 16 GB profile) | Not applicable | Enabled (`ALLOW_LOCAL_OLLAMA=true`) |

```mermaid
flowchart TD
    UI["React + TypeScript + Monaco + Recharts (HashRouter)"]
    UI -->|VITE_API_BASE_URL empty| BR["Standalone Browser Engine (TS + IndexedDB)"]
    UI -->|Optional backend URL| API["FastAPI Gateway (/api/v1 & /v1/chat/completions)"]
    API --> ENG["Python Engines (Doctor / Optimizer / Eval / Router / Reliability)"]
    ENG --> PROV["Provider Adapters: Demo · Gemini · OpenAI · Anthropic · Groq · Grok · Ollama"]
    API --> DB["SQLite WAL / PostgreSQL + OTel-Compatible Traces"]
```

---

## Verified Test Coverage & CI

- **Backend (`pytest`):** `22 / 22` passed, **86% total coverage** (including shared Python ↔ TypeScript parity suite!)
- **Frontend (`vitest`):** `9 / 9` passed (UI + shared parity suite)
- **Lint & Types:** `ruff` clean (`0` errors), `tsc --noEmit` clean (`0` errors)
- **Docker:** Multi-stage build verified in GitHub Actions `docker-smoke` job
- **Secret Scan:** Clean (no credentials committed or bundled in frontend)

---

## Measured Benchmarks (Apple Silicon arm64, Zero External API Charges)

| Workload | Python Backend (`3.12.16`) | Browser TS Engine (Node `v26.0.0` V8) |
|---|---|---|
| **Prompt Doctor (200 iter)** | P50 **0.206 ms** · **4,538 ops/s** | P50 **0.052 ms** · **12,598 ops/s** |
| **Eval Engine (1,000 cases)** | **37.49 ms** (**26,675 cases/s**) | **10.82 ms** (**92,404 cases/s**) |
| **Router Decision (200 iter)** | P50 **0.049 ms** (cache hit **0.003 ms**) | P50 **0.018 ms** |
| **Beam Search Optimizer (3 iter)** | **8.23 ms** (obj `0.8133` → `0.8133`) | **4.48 ms** (obj `0.8133` → `0.8133`) |

Raw measured JSON artifacts: [benchmarks/results/latest.json](benchmarks/results/latest.json), [benchmarks/results/browser_latest.json](benchmarks/results/browser_latest.json), and [benchmarks/results/live_pages_qa.json](benchmarks/results/live_pages_qa.json).

---

## Local Development, Docker, CLI & SDK

```bash
# Local full-stack (zero API keys needed)
make setup
make dev

# Single-container Docker
docker compose up --build

# CLI & CI regression gate
promptlab analyze prompt.txt --task classification
promptlab optimize prompt.txt --mode balanced --algorithm beam
promptlab evaluate --config examples/promptlab.yaml
promptlab regression --baseline baseline.json --candidate candidate.json
promptlab reliability prompt.txt
```

```python
from promptlab_sdk import PromptLabClient

client = PromptLabClient("http://127.0.0.1:8000")
report = client.analyze("Classify {{email}} into billing or support.", task_type="classification")
print(report["overall_score"], len(report["issues"]))
```

---

## Security Controls

See [docs/security/THREAT_MODEL.md](docs/security/THREAT_MODEL.md): session isolation, SSRF protection, ephemeral in-memory backend key vault (keys never stored in browser storage or DB), regex-only safe `{{var}}` templates, secret redaction, and privacy-first metadata-only tracing (`LOG_CONTENT=false` by default).

## License

MIT — see [LICENSE](LICENSE).
