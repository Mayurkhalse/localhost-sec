# Sprint 09.2 — AI Reasoning Responsiveness & UX Report

## 1. Root-Cause Diagnosis of the 15-Second Retest Observation
- **Why the 15s wait missed the response:** `config.py` sets `BASTIONX_AI_TIMEOUT=90.0` seconds and `retry_deadline_s=150.0` seconds for hosted `gemma-4-26b-a4b-it`.
- **Measured Live Chromium Inference:**
  - Browser request duration: `56,826 ms` (`56.83s`)
  - HTTP response status: `200 OK`
  - Model & Provider: `gemini / gemma-4-26b-a4b-it` (`operating_state: "ONLINE"`)
  - Execution classification: `AI_INFERENCE` (`origin: "AI_INFERENCE"`)
- **Conclusion:** The earlier test stopped waiting at `15s` before genuine hosted Gemma inference completed; the backend was not failing.

## 2. UX & Reliability Improvements
- **`frontend/src/services/api.ts`:** Added `AbortController` timeout (`95,000 ms`, aligned with `BASTIONX_AI_TIMEOUT=90s`) and typed `AIReasoningRequestError` distinguishing `TIMEOUT` (`AbortError`), `PROVIDER_ERROR` (`503`/`504`), and `ERROR`.
- **`frontend/src/components/AiReasoningView.tsx`:**
  - Added duplicate-submission prevention (`inFlightRef` + `disabled={busy || !selectedIncident}`).
  - Added live loading banner (`data-testid="ai-reasoning-loading"`) showing the incident ID under analysis, pipeline stages (`Building evidence context → Querying provider → Validating evidence & DDPS`), and elapsed seconds.
  - Added explicit execution classification badge (`AI_INFERENCE`, `DETERMINISTIC_FALLBACK (AI provider unavailable)`, `PROVIDER_ERROR`, `TIMEOUT`) and an actionable `Retry` button on error/timeout.
  - Preserved incident-grounded prompt-injection isolation, DDPS `Ω1–Ω5`, and Human Approval boundaries.
