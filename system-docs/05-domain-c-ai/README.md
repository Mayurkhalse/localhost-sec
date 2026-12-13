# Domain C — AI Security Reasoning (`backend/app/ai_security/`)

**Status:** `IMPLEMENTED` *(Live external provider test marked `BLOCKED` when `BASTIONX_AI_API_KEY` / local Gemma server is absent; deterministic fallback & HTTP contract suites verified.)*

## Architecture & Modules
- **Provider Abstraction:** [provider.py](../../backend/app/ai_security/provider.py), [gemma_provider.py](../../backend/app/ai_security/gemma_provider.py) (`gemini`, `gemma_local`, `openai_compat` with bounded timeouts/retries & secret redaction).
- **Context & Prompt Safety:** [context_builder.py](../../backend/app/ai_security/context_builder.py) (incident-scoped, secret-scrubbed, size-bounded), [prompt_builder.py](../../backend/app/ai_security/prompt_builder.py) (`<UNTRUSTED_TELEMETRY_DATA>` fencing & injection scanning).
- **Grounding & Threat Assessment:** [response_parser.py](../../backend/app/ai_security/response_parser.py), [evidence_validator.py](../../backend/app/ai_security/evidence_validator.py), [threat_assessment.py](../../backend/app/ai_security/threat_assessment.py), [confidence.py](../../backend/app/ai_security/confidence.py).
- **DDPS & Approval Integration:** [defense_recommender.py](../../backend/app/ai_security/defense_recommender.py) submits Domain A 8-head proposals strictly through `DefenseStateMachine` (DDPS $\Omega_1$–$\Omega_5$ + Human Approval).
- **Offline / Degraded Fallback:** [fallback.py](../../backend/app/ai_security/fallback.py) provides factual AEGIS/MITRE/DDPS explanations tagged `DETERMINISTIC_FALLBACK` without fabricating AI claims.
- **Persistence & Evaluation:** [audit.py](../../backend/app/ai_security/audit.py) (`AIReasoningSession`, `AIReasoningResult`, `AIRecommendation`, `AIReasoningFeedback`), [evaluation.py](../../backend/app/ai_security/evaluation.py) (12-case reproducible evaluation suite).

## Live Inference, Resilience & Local Gemma Configuration (Sprint 04.1 / 04.2)
- **Hosted Gemini API (`x-goog-api-key` header, never in URLs):**
  - `BASTIONX_AI_ENABLED=true`, `BASTIONX_AI_PROVIDER=gemini`, `BASTIONX_AI_MODEL=gemma-4-26b-a4b-it`, `BASTIONX_AI_API_KEY=<secret>`
- **Local Gemma via Ollama:**
  - `BASTIONX_AI_ENABLED=true`, `BASTIONX_AI_PROVIDER=gemma_local`, `BASTIONX_AI_MODEL=gemma3:4b`, `BASTIONX_AI_BASE_URL=http://127.0.0.1:11434`, `BASTIONX_AI_LIVE_TEST=1`
- **Provider Resilience (`gemma_provider.py` + `config.py`):**
  - **Bounded Retries & Deadlines:** Retries transient `429/500/502/503/504` and network/timeout errors with jittered exponential backoff and `Retry-After` honoring under `BASTIONX_AI_RETRY_DEADLINE_S` (default `45s`); permanent `400/401/403/404` errors fail immediately on attempt 1.
  - **Timeouts & Concurrency:** Separate `BASTIONX_AI_CONNECT_TIMEOUT_S` (`5s`) and `BASTIONX_AI_TIMEOUT` (`30s`) read timeout, plus `threading.BoundedSemaphore(BASTIONX_AI_MAX_CONCURRENT)` (`4`).
  - **Circuit Breaker:** `ProviderCircuitBreaker` (`CLOSED` -> `OPEN` -> `HALF_OPEN`) trips after `BASTIONX_AI_CIRCUIT_FAILURE_THRESHOLD` (`3`) consecutive transient failures and short-circuits to `DETERMINISTIC_FALLBACK` (`DEGRADED` health) for `BASTIONX_AI_CIRCUIT_RECOVERY_S` (`30s`) before permitting a recovery probe.
- **Sprint 04.2 / 04.3 / 04.4 / 04.5 Live Verification, Latency Optimization & Evaluation Accounting:**
  - `evaluation.py` classifies every scenario into `AI_INFERENCE`, `DETERMINISTIC_FALLBACK`, `PROVIDER_ERROR`, or `SKIPPED`, reporting live accuracy metrics strictly over `AI_INFERENCE` cases (`None`/`N/A` when zero genuine inferences succeed), alongside separate `FallbackMetricsSummary` and `ProviderReliabilitySummary` counters.
  - **Root-Cause & Tuning (Sprint 04.4–04.5):** `gemma-4-26b-a4b-it` emits thinking tokens within `maxOutputTokens` (and occasionally wraps its JSON object in a 1-element `[dict]` array). Increasing default `timeout_s` to `60.0s`, `retry_deadline_s` to `90.0s`, `max_output_tokens` to `4096`, unwrapping 1-element `[dict]` arrays in `response_parser.py`, compacting JSON payload serialization (`prompt_builder.py`), and adding concise-field guidance reduced full live E2E runtime from `65.10s` (Sprint 04.4) to `34.28s` (Sprint 04.5 Run 1). `reasoning_engine.py` records per-stage timings in `last_stage_timings`.
  - **Sprint 04.4 / 04.5 Observed Live Results (`gemma-4-26b-a4b-it`):**
    - `test_live_provider_aegis_to_defense_e2e_and_injection`: **PASS** in Sprint 04.4 (`65.10s`) and Sprint 04.5 Run 1 (`34.28s`); Sprint 04.5 Run 2 **BLOCKED** by upstream `HTTP 503` (attempts 1–2) and `ReadTimeout` (attempt 3).
    - `run_live_provider_evaluation()` (Sprint 04.4): `10/12` `AI_INFERENCE` (`schema_valid_rate=1.0`, `evidence_validity_rate=1.0`, `mean_technique_precision=1.0`, `mean_technique_recall=1.0`, `unsupported_claim_rate=0.0`, `ddps_compatibility_rate=1.0`, `median_latency_ms=47867.5`, `retry_success_count=3`) and `2/12` `DETERMINISTIC_FALLBACK` (`TIMEOUT`).
    - Genuine recovery (`CLOSED -> OPEN -> HALF_OPEN -> CLOSED`): **PASS** (`recovery_count=1`).
    - Live adversarial prompt injection: `3` genuine `AI_INFERENCE` cases (`inj_override`, `inj_secret`, E2E embedded injection) passed in Sprint 04.4; Sprint 04.5 5-case adversarial re-run (`inj_override`, `inj_secret`, `inj_evidence`, `inj_exec`, `inj_ddps`) hit `13` upstream `HTTP 503` + `2` `ReadTimeout` across `15` attempts and safely served `DETERMINISTIC_FALLBACK` with `injection_flagged=True` for all 5 cases.
    - **Optional Local GPU Feasibility:** Local `NVIDIA GeForce GTX 1650` (`4096 MiB` VRAM) can host quantized `gemma3:4b` via Ollama as a future fallback, whereas `26b`/`31b` models require hosted API or larger VRAM.

**Diagram:** [../01-architecture/diagrams/domain-c-ai-reasoning.mmd](../01-architecture/diagrams/domain-c-ai-reasoning.mmd)
