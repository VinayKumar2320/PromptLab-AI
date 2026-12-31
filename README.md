# PromptLab AI

**Test smarter prompts. Build reliable AI. Optimize every inference.**

An open-source **LLM Evaluation, Optimization & Reliability Engineering Platform** uniting the core engineering workflows of observability, automated regression testing, multi-provider routing, prompt optimization, and security auditing in one cohesive full-stack application.

![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)
![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB.svg)
![React + TypeScript](https://img.shields.io/badge/Frontend-React%20%2B%20TypeScript-61DAFB.svg)
![FastAPI](https://img.shields.io/badge/Backend-FastAPI-009688.svg)

---

## Core Capabilities

| Module | What It Does |
|---|---|
| **Prompt Doctor** | 16-category deterministic analysis with Monaco inline highlights, transparent weighted formulas, and side-by-side improved diffs. |
| **Prompt Optimizer** | Greedy, beam, and evolutionary search with 10 strategies, 7 objectives, dev/held-out test splits, and Pareto-front trade-off analysis. |
| **Multi-Model Playground** | Parallel comparison across 10 provider adapters (Gemini, OpenAI, Anthropic, Groq, xAI Grok, OpenRouter, Mistral, Hugging Face, Ollama, custom OpenAI-compatible) with SSE streaming, bounded concurrency, exponential backoff retries, and metric provenance tags. |
| **Evaluation Engine** | Deterministic (exact, regex, JSON Schema, numeric tolerance, keywords, length, classification P/R/F1), semantic TF-IDF cosine similarity (offline zero-download), and rubric heuristic evaluators with 95% confidence intervals. |
| **Dataset Management** | 10 preloaded MIT-licensed synthetic datasets with provenance metadata, CSV/JSON/JSONL import, synthetic case generation, dev/test splitting, and export. |
| **Automated Benchmarking** | Async experiment runner with lifecycle tracking, cancellation, budget guards, Pareto scatter plots, and CSV/JSON/HTML report export. |
| **Intelligent Model Router** | OpenAI-compatible gateway (`POST /v1/chat/completions`) with 6 strategies, circuit breakers, session-isolated exact + opt-in semantic caching, PII bypass, fallback, and explainable rationale. |
| **Reliability & Security Lab** | AgentGuard-inspired 13-check synthetic sandbox auditing prompt injection, instruction override, canary secret leakage, schema compliance, hallucination guardrails, and looping. |
| **Prompt Registry** | Git-inspired prompt version control, side-by-side Monaco diffs, quality tracking, and safe regex-only `{{variable}}` rendering. |
| **Regression Tests & CI/CD** | Accuracy/latency/token gate enforcement via API, CLI (`promptlab`), Python SDK (`PromptLabClient`), and GitHub Actions. |
| **Observability** | OpenTelemetry-compatible request lifecycle trace explorer with span waterfalls and privacy-first metadata logging (`LOG_CONTENT=false` default). |
| **Settings & Key Vault** | Mode switcher (Instant Demo / BYOK Live / Local Ollama / Custom Endpoint), ephemeral in-memory session keys, SSRF protection, and Apple Silicon M1 Pro 16 GB recommendations. |

---

## System Architecture

```mermaid
flowchart TD
    UI["React + TypeScript + Monaco + Recharts"] --> API["FastAPI Gateway (/api/v1 & /v1/chat/completions)"]
    API --> PD["Prompt Doctor (16 Deterministic Rules)"]
    API --> OPT["Prompt Optimizer (Greedy / Beam / Evolutionary + Pareto)"]
    API --> EVAL["Evaluation Engine (Deterministic / TF-IDF Semantic / Rubric)"]
    API --> EXP["Async Experiment Scheduler (Bounded Concurrency)"]
    API --> RTR["Intelligent Model Router (Circuit Breakers + Session Cache)"]
    API --> REL["Reliability Lab (13 Synthetic Security Checks)"]
    RTR --> PROV["Provider Abstraction Layer"]
    EXP --> PROV
    PROV --> P1["Demo Recorded | OpenAI | Anthropic | Gemini | Groq | Grok | Ollama | Custom"]
    API --> DB["SQLite WAL / PostgreSQL"]
    API --> OTEL["OpenTelemetry-Compatible Traces (Privacy-First)"]
```

## Prompt Optimization Pipeline

```mermaid
flowchart LR
    A["Baseline Prompt"] --> B["Split Dataset (Dev / Held-Out Test)"]
    B --> C["Apply Strategies (10 Rules)"]
    C --> D["Evaluate Candidates on Dev Set"]
    D --> E["Rank via Mode Objective + Pareto Front"]
    E --> F{"Converged or Max Iterations?"}
    F -- No --> C
    F -- Yes --> G["Validate Winner on Held-Out Test Set"]
```

## Execution Modes & Honesty Guarantee

- **Instant Demo Mode (default, zero API key):** Real deterministic prompt analysis, rule-based optimization, real deterministic/TF-IDF evaluations, and preloaded genuine recorded synthetic benchmarks. Every metric is transparently tagged (`demo_deterministic_preview`, `recorded_benchmark`, `deterministic_proxy`).
- **Live BYOK Mode:** Visitors supply temporary session-scoped API keys stored exclusively in ephemeral server memory (never written to disk, DB, or logs).
- **Local Ollama Mode:** Connect local Apple Silicon / desktop Ollama (`http://127.0.0.1:11434`) with bounded concurrency and `keep_alive` tuning.

---

## Quick Start

### Local Development

```bash
make setup
make dev
```

- Frontend: `http://localhost:5173`
- Backend API: `http://localhost:8000`
- Interactive OpenAPI Docs: `http://localhost:8000/api/docs`

### Docker (Single Command)

```bash
docker compose up --build
```

Open `http://localhost:8000`.

### CLI & Python SDK

```bash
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

## Testing & Benchmarks

```bash
make test        # Pytest backend coverage + Vitest frontend suite
make lint        # Ruff + TypeScript strict check
make benchmark   # Deterministic local infrastructure benchmark (no API charges)
```

Measured benchmark results are written to [benchmarks/results/LATEST.md](benchmarks/results/LATEST.md).

## Security

See [docs/security/THREAT_MODEL.md](docs/security/THREAT_MODEL.md) for session isolation, SSRF protection, secret redaction, safe template rendering, and known limitations.

## License

MIT — see [LICENSE](LICENSE).
