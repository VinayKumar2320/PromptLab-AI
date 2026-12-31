# PromptLab AI — Measured Deterministic Benchmarks

- **Generated:** `2026-12-31T21:25:43.654382+00:00`
- **Platform:** `macOS-26.6.2-arm64-arm-64bit` (arm64)
- **Python:** `3.12.16`
- **Workload:** Deterministic local infrastructure benchmarks (zero external API calls)

## Prompt Doctor Latency
- P50: **0.206 ms** | P95: **0.257 ms** | Throughput: **4538.1 ops/s**

## Evaluation Engine Scaling
| Test Cases | Total (ms) | ms / Case | Throughput (cases/s) |
|---:|---:|---:|---:|
| 10 | 0.61 | 0.0614 | 16297.7 |
| 50 | 2.0 | 0.04 | 24991.1 |
| 100 | 3.73 | 0.0373 | 26798.3 |
| 500 | 19.03 | 0.0381 | 26280.1 |
| 1000 | 37.49 | 0.0375 | 26675.6 |

## Router & Exact-Match Cache
- Routing decision P50: **0.049 ms** | P95: **0.052 ms**
- Cache hit P50: **0.003 ms** | P95: **0.003 ms**

## Beam Search Optimizer (3 iterations)
- Elapsed: **8.23 ms** | Objective: **0.8133 → 0.8133** | Pareto candidates: **4**
