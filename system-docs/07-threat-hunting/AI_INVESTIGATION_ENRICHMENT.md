# AI Investigation Enrichment

- Reuses [service.py](../../backend/app/ai_security/service.py) (`AISecurityService` / `GemmaProvider` `gemma-4-26b-a4b-it`).
- AI hypotheses are stored separately from confirmed investigation facts (`category="AI_HYPOTHESIS"` in `InvestigationEvidence`), preserve authoritative AEGIS severity, remain fenced inside `<UNTRUSTED_TELEMETRY_DATA>`, and classify execution origin (`AI_INFERENCE` vs `DETERMINISTIC_FALLBACK`).
