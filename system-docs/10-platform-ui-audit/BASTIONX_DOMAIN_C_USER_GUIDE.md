# BastionX — Domain C: AI Security Reasoning User Guide

## 1. UI Location
- Sidebar -> **AI reasoning** (`AiReasoningView`).

## 2. How Domain C Works
1. **Provider Health Banner:** Calls `GET /api/v1/ai/provider/health` to display the active provider (`gemini` / `gemma-4-26b-a4b-it`) and operating state (`AI_INFERENCE`, `DETERMINISTIC_FALLBACK`, `PROVIDER_ERROR`, or `SKIPPED`).
2. **Incident-Grounded Analysis:** Rather than accepting arbitrary freeform user prompts in the UI, `AiReasoningView` loads persisted AEGIS incidents (`GET /api/v1/aegis/incidents`), displays prior persisted analyses (`GET /api/v1/ai/incidents/{id}/analysis`), and submits **Request AI Reasoning** (`POST /api/v1/ai/incidents/{id}/reason`).
3. **Untrusted Telemetry Isolation & Evidence Grounding:** `context_builder.py` packages structured incident/detection/intel evidence, separates untrusted telemetry payloads with prompt-injection guards, and validates model output via `response_parser.py` + `evidence_validator.py`.
4. **DDPS & Human Approval Gate:** Recommended actions can be submitted (`submitAIRecommendation`) only through DDPS `Ω1–Ω5` validation and the Human Approval queue. The AI never executes defensive actions directly.
5. **Fallback Transparency:** When the external provider is unavailable or returns HTTP `503`/timeout, `operating_state` explicitly reports `DETERMINISTIC_FALLBACK` or `PROVIDER_ERROR` rather than masquerading as live `AI_INFERENCE`.
