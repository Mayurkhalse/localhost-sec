# Sprint 06.2 — Provider Reliability, Fallback & Recovery Report

**Date:** 2026-12-14
**Model:** `gemma-4-26b-a4b-it` (`timeout_s=90.0`, `connect_timeout_s=5.0`, `max_retries=2`, `retry_deadline_s=150.0`, `max_concurrent=4`, `circuit_failure_threshold=3`, `circuit_recovery_s=30.0`)

## 1. Fallback & Circuit Breaker Verification

Verified in `backend/tests/unit/test_sprint_06_2_fallback_recovery.py::test_sprint_06_2_fallback_and_circuit_breaker_recovery` (**PASSED in 1.25s**):
- **HTTP 503** and **HTTP 429** (with `Retry-After`) safely transitioned to `DETERMINISTIC_FALLBACK`, preserved AEGIS severity (`HIGH`/`CRITICAL`), and tripped `ProviderCircuitBreaker` to `OPEN`.
- **ReadTimeout** safely transitioned to `DETERMINISTIC_FALLBACK`.
- After `circuit_recovery_s` cooldown, a subsequent `HTTP 200` probe succeeded (`AI_INFERENCE`) and restored circuit state to `CLOSED`.

## 2. Live Hosted Provider Observations

- Across the 3 consecutive live E2E runs, `gemma-4-26b-a4b-it` experienced 1 transient `HTTP 503` on Run 3, which recovered cleanly on bounded retry (`retry_success_count=1`) without tripping the circuit breaker.
- Standalone `test_live_gemma_provider_inference_when_configured` also passed during Sprint 06.1.
