# AI Integration & Evidence Provenance

## Advisory-Only AI Boundary

`POST /api/v1/autonomous/explain` delegates to `AISecurityReasoningService.analyze_incident(..., strict_evidence=True)` (`backend/app/ai_security/service.py`) after verifying tenant ownership of `incident_id` via `_assert_incident_tenant_access`.

## Provenance & Fallback Honesty

- Response includes `model_metadata`, `validation_status`, `evidence`, `uncertainties`, and `recommended_actions`.
- When the hosted Gemma 4 provider (`gemma-4-26b-a4b-it`) succeeds, `model_metadata` records genuine `AI_INFERENCE` provenance and model identity.
- When upstream capacity returns HTTP 503 or times out, the existing circuit breaker and deterministic fallback activate cleanly without fabricating AI inference metrics or weakening DDPS/Human Approval gates.

## Prompt-Injection Defense

- Untrusted telemetry fields (such as `metrics.note`) are isolated and sanitized by the Domain C prompt-injection detector before/after model reasoning.
- AI recommendations remain purely advisory; no AI output can directly execute a defensive action or bypass DDPS Ω1–Ω5.
