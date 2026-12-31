# PromptLab AI

**Test smarter prompts. Build reliable AI. Optimize every inference.**

[![Live Demo](https://img.shields.io/badge/Live%20Demo-GitHub%20Pages-6366f1?style=flat-square&logo=github)](https://vinaykumar2320.github.io/PromptLab-AI/)
[![Live API](https://img.shields.io/badge/Public%20API-Render%20Free-10b981?style=flat-square&logo=render)](https://promptlab-ai-api.onrender.com/api/v1/health)
[![CI](https://github.com/VinayKumar2320/PromptLab-AI/actions/workflows/ci.yml/badge.svg)](https://github.com/VinayKumar2320/PromptLab-AI/actions/workflows/ci.yml)
[![Deploy Pages](https://github.com/VinayKumar2320/PromptLab-AI/actions/workflows/deploy-pages.yml/badge.svg)](https://github.com/VinayKumar2320/PromptLab-AI/actions/workflows/deploy-pages.yml)
![Coverage](https://img.shields.io/badge/Backend%20Coverage-86%25-10b981?style=flat-square)
![Release](https://img.shields.io/badge/Release-v1.3.0-violet?style=flat-square)
![License: MIT](https://img.shields.io/badge/License-MIT-blue?style=flat-square)

- **Live Frontend (GitHub Pages, \$0/mo):** [https://vinaykumar2320.github.io/PromptLab-AI/](https://vinaykumar2320.github.io/PromptLab-AI/)
- **Live FastAPI Backend (Render Free, \$0/mo):** [https://promptlab-ai-api.onrender.com](https://promptlab-ai-api.onrender.com)
- **Interactive OpenAPI Docs:** [https://promptlab-ai-api.onrender.com/api/docs](https://promptlab-ai-api.onrender.com/api/docs)

*Zero login required. Zero API key required for Instant Demo. Auto-discovers the Render backend in the background with non-blocking cold-start handling and automatic standalone browser fallback.*

---

## Live Demo Walkthrough (`v1.3.0`)

![PromptLab AI v1.3.0 Walkthrough](assets/demo-v13.gif)

## Product Screenshots (`v1.3.0`)

| Landing & Live Preview | Prompt Doctor (Monaco Inline Highlights) |
|---|---|
| ![Landing Page](assets/screenshots/10-v13-landing.png) | ![Prompt Doctor](assets/screenshots/12-v13-prompt-doctor.png) |

| Connected Dashboard (`API LIVE · v1.3.0`) | Mobile Dashboard (Responsive) |
|---|---|
| ![Connected Dashboard](assets/screenshots/11-v13-connected-dashboard.png) | ![Mobile Dashboard](assets/screenshots/08-mobile-dashboard.png) |

---

## What's New in v1.3.0 — Reasoning Token Budget Fix & Multi-Model Reliability

- **Reasoning-Model Token Headroom:** `is_reasoning_model()` and `resolve_effective_max_tokens()` automatically allocate `>=256` output tokens for reasoning-enabled models (`gemini-2.5/3.*`, `o1/o3/o4`, `qwen3`, `deepseek-r1`) even when callers request tiny budgets (`max_tokens=48`).
- **Explicit Failure Classification:** Separates `empty_response`, `truncated` (`MAX_TOKENS` / `length`), `timeout`, and `provider_error` — plus `reasoning_tokens` accounting (`thoughtsTokenCount` / `<think>` stripping).
- **Bounded Adaptive Retry:** Retries **only** recoverable token-budget truncation/empty output (max 1 adaptive budget doubling up to `2048`). **Never retries incorrect answers.**
- **Ollama Thinking Control:** `disable_thinking=True` passes `think: false` for fast, deterministic classification (**`283 ms` P50** vs `11,672 ms` thinking mode — **41× faster**).
- **SSRF Redirect Hardening:** Enforced `follow_redirects=False` on outbound provider HTTP calls and expanded `redact_secrets()` for `x-goog-api-key` / `x-api-key` headers.
- **Balanced 120-Case Benchmark Suite:** [datasets/benchmark_120.json](datasets/benchmark_120.json) (`6` categories × `20` cases, seeded `60 dev / 30 val / 30 test` splits, MIT license).

---

## Verified Live Multi-Model Benchmark (`v1.3.0`, Before vs. After Fix)

Measured on balanced 12-case email classification slice (`3` per class) from [benchmark_120.json](datasets/benchmark_120.json) requesting `max_tokens=48` (auto-bumped to `256` headroom). Raw artifact: [v13_multimodel_bench.json](benchmarks/results/v13_multimodel_bench.json).

| Metric | `gemini/gemini-3.5-flash-lite` | `ollama/qwen3:8b` (`disable_thinking=True`) |
|---|---:|---:|
| **Accuracy** | **100.0% (`12/12`)** | **91.7% (`11/12`)** |
| **Macro Precision / Recall / F1** | **1.000 / 1.000 / 1.000** | **0.9375 / 0.9167 / 0.9143** |
| **Empty Response Rate** | **0.0%** *(was 50–100% before fix)* | **0.0%** *(was 100% before fix)* |
| **Truncation / Error / Retry Rate** | **0.0% / 0.0% / 0.0%** | **0.0% / 0.0% / 0.0%** |
| **P50 / P95 Latency** | **501.64 ms / 851.06 ms** | **283.31 ms / 7,686.16 ms** *(1 cold load)* |
| **Input / Output Tokens** | `631` / `18` | `798` / `27` |
| **Estimated Cost** | **\$0.00** (free tier) | **\$0.00** (local M1 Pro 16 GB) |

*Limitations: Groq and OpenRouter API keys were not configured in this environment and were not fabricated. 12-case slice was chosen to stay cleanly inside Gemini free-tier RPM quotas.*

---

## Production Architecture (\$0/Month Mandatory Cost)

```mermaid
flowchart TD
    V["Visitor Browser (No Login / No API Key Required)"]
    V --> GH["GitHub Pages Frontend (React + TS + Monaco + Recharts, HashRouter)"]
    GH -->|Instant default boot| BR["Standalone Browser Engine (TS + IndexedDB)"]
    GH -.->|Non-blocking auto-discovery & fallback| R["Render Free FastAPI API (HTTPS, 512 MB RAM)"]
    R --> SEC["PUBLIC_DEMO_MODE=true · Strict CORS · SSRF + No-Redirect · Ephemeral Keys"]
    SEC --> ENG["Doctor | Optimizer | Live Opt | Eval | LLM Judge | Embeddings | Router | Reliability"]
    ENG --> PROV["Reasoning-Aware Adapters: Gemini · OpenAI · Anthropic · Groq · Grok · OpenRouter · Mistral · HF"]
    R --> DB["SQLite WAL (Ephemeral) + Redacted Traces (LOG_CONTENT=false)"]
```

---

## Verified Test Coverage & CI

- **Backend (`pytest`):** **`36 / 36` passed**, **`86%` total coverage** (`prompt_doctor.py` 93%, `optimizers/engine.py` 92%, `observability/service.py` 92%, `security.py` 91%, `live_optimizer.py` 88%, `evaluators/engine.py` 88%, `reliability/engine.py` 87%, `providers/base.py` 85%, `providers/adapters.py` 81%).
- **Frontend (`vitest`):** **`9 / 9` passed** (UI + shared Python ↔ TypeScript parity suite).
- **Live Production Verification (`v1.3.0`):** Render health & OpenAPI confirmed `version: "1.3.0"` (`HTTP/2 200`, `130–165 ms` warm); `13/13` live security checks passed (SSRF/metadata/loopback blocking, `403` on custom/Ollama, secret redaction, strict CORS, cross-session isolation, ephemeral key cleanup); `4/4` live Gemini `max_tokens=48` classification passed (`0` empty responses); raw artifacts: [render_live_verification.json](benchmarks/results/render_live_verification.json), [v13_production_verification.json](benchmarks/results/v13_production_verification.json).
- **Cross-Browser Playwright QA:** **Chromium ✓ · Firefox ✓ · WebKit ✓** (connected to Render `v1.3.0` + offline standalone fallback, `0` console/page errors; [v12_live_integration_qa.json](benchmarks/results/v12_live_integration_qa.json)).
- **Deterministic Infrastructure Benchmarks:** Prompt Doctor **0.206 ms P50 (Python)** / **0.052 ms P50 (TS)**; 1,000-case evaluation **37.49 ms (Python)** / **10.82 ms (TS)**; Cache hit **0.003 ms P50**.

---

## Reproducible Commands

```bash
# Local full-stack (zero API keys needed)
make setup && make dev

# Generate 120-case benchmark dataset & run suites
python scripts/generate_benchmark_120.py
make test
make benchmark
python scripts/run_v13_benchmarks.py    # Live Gemini / local Ollama
```

## Security & License

See [docs/security/THREAT_MODEL.md](docs/security/THREAT_MODEL.md). Zero secrets committed or bundled in `VITE_*` variables. MIT License — see [LICENSE](LICENSE).
