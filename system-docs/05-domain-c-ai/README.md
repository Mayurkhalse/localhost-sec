# Domain C — AI Security Reasoning (`backend/app/ai_security/`)

**Status:** `IMPLEMENTED` *(Live external provider test marked `BLOCKED` when `BASTIONX_AI_API_KEY` / local Gemma server is absent; deterministic fallback & HTTP contract suites verified.)*

## Architecture & Modules
- **Provider Abstraction:** [provider.py](../../backend/app/ai_security/provider.py), [gemma_provider.py](../../backend/app/ai_security/gemma_provider.py) (`gemini`, `gemma_local`, `openai_compat` with bounded timeouts/retries & secret redaction).
- **Context & Prompt Safety:** [context_builder.py](../../backend/app/ai_security/context_builder.py) (incident-scoped, secret-scrubbed, size-bounded), [prompt_builder.py](../../backend/app/ai_security/prompt_builder.py) (`<UNTRUSTED_TELEMETRY_DATA>` fencing & injection scanning).
- **Grounding & Threat Assessment:** [response_parser.py](../../backend/app/ai_security/response_parser.py), [evidence_validator.py](../../backend/app/ai_security/evidence_validator.py), [threat_assessment.py](../../backend/app/ai_security/threat_assessment.py), [confidence.py](../../backend/app/ai_security/confidence.py).
- **DDPS & Approval Integration:** [defense_recommender.py](../../backend/app/ai_security/defense_recommender.py) submits Domain A 8-head proposals strictly through `DefenseStateMachine` (DDPS $\Omega_1$–$\Omega_5$ + Human Approval).
- **Offline / Degraded Fallback:** [fallback.py](../../backend/app/ai_security/fallback.py) provides factual AEGIS/MITRE/DDPS explanations tagged `DETERMINISTIC_FALLBACK` without fabricating AI claims.
- **Persistence & Evaluation:** [audit.py](../../backend/app/ai_security/audit.py) (`AIReasoningSession`, `AIReasoningResult`, `AIRecommendation`, `AIReasoningFeedback`), [evaluation.py](../../backend/app/ai_security/evaluation.py) (12-case reproducible evaluation suite).

## Live Inference & Local Gemma Configuration (Sprint 04.1)
- **Hosted Gemini API (`x-goog-api-key` header, never in URLs):**
  - `BASTIONX_AI_ENABLED=true`, `BASTIONX_AI_PROVIDER=gemini`, `BASTIONX_AI_MODEL=gemma-3-27b-it`, `BASTIONX_AI_API_KEY=<secret>`
- **Local Gemma via Ollama:**
  - `BASTIONX_AI_ENABLED=true`, `BASTIONX_AI_PROVIDER=gemma_local`, `BASTIONX_AI_MODEL=gemma3:4b`, `BASTIONX_AI_BASE_URL=http://127.0.0.1:11434`, `BASTIONX_AI_LIVE_TEST=1`
- **Verification:** Run `pytest -m live_provider -v` (reports `BLOCKED` if credentials/server are absent).

**Diagram:** [../01-architecture/diagrams/domain-c-ai-reasoning.mmd](../01-architecture/diagrams/domain-c-ai-reasoning.mmd)
