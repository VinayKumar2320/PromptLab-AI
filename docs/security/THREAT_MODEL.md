# PromptLab AI Threat Model & Security Controls

## Scope

This threat model covers:
1. Public zero-login Instant Demo deployment
2. Bring-Your-Own-Key (BYOK) session-scoped provider integrations
3. Custom OpenAI-compatible endpoints and local Ollama integration
4. Uploaded evaluation datasets (CSV / JSON / JSONL)
5. Multi-user session isolation

## Key Threats & Mitigations

| Threat | Mitigation |
|---|---|
| **Cross-session data leakage** | Every mutable table (`prompts`, `datasets`, `evaluations`, `experiments`, `routing_decisions`, `reliability_reports`, `request_traces`, `cache_entries`) is strictly scoped by validated `X-Session-Id`. Semantic cache is opt-in and isolated per session. |
| **API key exposure in logs/DB/URLs** | Keys live only in `SessionCredentialVault` (ephemeral in-memory TTL store), never written to SQLite/PostgreSQL. Gemini keys are passed via `x-goog-api-key` header (not query param). `redact_secrets()` strips API keys and bearer tokens from errors and spans. |
| **Server-Side Request Forgery (SSRF)** | `validate_external_url()` rejects non-HTTP(S) schemes, URL credentials, cloud metadata endpoints (`169.254.169.254`), and private/loopback IP ranges when `SSRF_BLOCK_PRIVATE_IPS=true`. Local Ollama loopback is allowed only when `ALLOW_LOCAL_OLLAMA=true`. |
| **Template Code Injection (SSTI)** | `render_safe_template()` uses regex-only `{{variable}}` substitution — zero Jinja2 evaluation, zero Python/JS execution. |
| **Sensitive Prompt Caching / Logging** | Raw prompt and response content logging (`LOG_CONTENT`) is **OFF by default**. Prompts matching PII/secret regexes automatically bypass caching and trigger privacy-strict local/demo routing. |
| **DoS / Resource Exhaustion** | Sliding-window per-session rate limiting, request body size cap (`MAX_REQUEST_SIZE_MB`), dataset upload size cap (`MAX_UPLOAD_SIZE_MB`, max 1,000 rows), bounded `asyncio.Semaphore` concurrency, token/cost experiment budget guards, and job cancellation. |
| **XSS / Clickjacking / MIME Sniffing** | Security headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`), HTML escaping in benchmark exports, and React auto-escaping. |

## Known Limitations

- Public demo uses an ephemeral in-memory rate limiter and credential vault (single-process). For horizontally scaled deployments, enable Redis.
- Passing the synthetic Reliability & Security Lab suite does **not** guarantee immunity against novel adversarial prompts or production jailbreaks.
- Local Ollama should never be exposed directly to the public internet.
