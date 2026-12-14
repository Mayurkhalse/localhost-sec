# Sprint 09.2 — Live Chromium Acceptance Retest

Executed in headless Chromium (`1440x900`) against live FastAPI + React SPA (`http://127.0.0.1:8015/`) backed by PostgreSQL 16, Redis 7, Neo4j 5, and hosted Gemma 4:

| Finding Re-Tested | Before Sprint 09.2 | After Sprint 09.2 (Observed) | Status |
|---|---|---|---|
| **Platform Overview Stats** | `401` on unauth load | `0` unauth `401`s; `200` when signed in with live DB counts | **PASS** |
| **Pre-Simulation Fallback Metrics** | `404` + hardcoded `39.8%`, `98.2%` | `200` `NOT_STARTED`, `0` console errors, `"No simulation results available."`, `"—"` placeholders | **PASS** |
| **Parallel Instance Cards** | Seeded pre-run values | `"—"` before run; `45.7%` / `0.38` live computed values after `Run simulation` (`COMPLETED`) | **PASS** |
| **Black Sky Benchmark Table & Charts** | `404` + seeded defaults pre-run | `no-benchmark-results` empty state pre-run; live `exp-live` `COMPLETED` metrics post-run | **PASS** |
| **Request AI Reasoning** | Timed out in 15s test wait; no stage/timeout UX | Loading banner + duplicate lock verified; `POST /api/v1/ai/reason` returned `200` (`AI_INFERENCE`, `gemma-4-26b-a4b-it`) in `56,826 ms` | **PARTIAL** *(no freeform prompt box; incident-grounded only by design)* |
