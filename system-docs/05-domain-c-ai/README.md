# Domain C — AI Security Reasoning (`backend/app/ai_security/`)

**Status:** `IMPLEMENTED` *(Live external provider test marked `BLOCKED` when `BASTIONX_AI_API_KEY` / local Gemma server is absent; deterministic fallback & HTTP contract suites verified.)*

## Architecture & Modules
- **Provider Abstraction:** [provider.py](../../backend/app/ai_security/provider.py), [gemma_provider.py](../../backend/app/ai_security/gemma_provider.py) (`gemini`, `gemma_local`, `openai_compat` with bounded timeouts/retries & secret redaction).
- **Context & Prompt Safety:** [context_builder.py](../../backend/app/ai_security/context_builder.py) (incident-scoped, secret-scrubbed, size-bounded), [prompt_builder.py](../../backend/app/ai_security/prompt_builder.py) (`<UNTRUSTED_TELEMETRY_DATA>` fencing & injection scanning).
- **Grounding & Threat Assessment:** [response_parser.py](../../backend/app/ai_security/response_parser.py), [evidence_validator.py](../../backend/app/ai_security/evidence_validator.py), [threat_assessment.py](../../backend/app/ai_security/threat_assessment.py), [confidence.py](../../backend/app/ai_security/confidence.py).
- **DDPS & Approval Integration:** [defense_recommender.py](../../backend/app/ai_security/defense_recommender.py) submits Domain A 8-head proposals strictly through `DefenseStateMachine` (DDPS $\Omega_1$–$\Omega_5$ + Human Approval).
- **Offline / Degraded Fallback:** [fallback.py](../../backend/app/ai_security/fallback.py) provides factual AEGIS/MITRE/DDPS explanations tagged `DETERMINISTIC_FALLBACK` without fabricating AI claims.
- **Persistence & Evaluation:** [audit.py](../../backend/app/ai_security/audit.py) (`AIReasoningSession`, `AIReasoningResult`, `AIRecommendation`, `AIReasoningFeedback`), [evaluation.py](../../backend/app/ai_security/evaluation.py) (12-case reproducible evaluation suite).

**Diagram:** [../01-architecture/diagrams/domain-c-ai-reasoning.mmd](../01-architecture/diagrams/domain-c-ai-reasoning.mmd)
