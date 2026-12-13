# Sprint 06 — Test & Verification Report

**Date:** 2026-12-14
**Environment:** Windows, `.venv` Python 3.11.0, live PostgreSQL 16 (port 5433), Redis, Docker 29.9.3, hosted Gemini/Gemma API (`live_provider`).

---

## 1. Test Execution Summary

| Check | Command | Outcome | Details |
|---|---|---|---|
| **Non-live Backend Regression** | `.\.venv\Scripts\python.exe -m pytest -m "not live_provider" -q` | PASS | `110 passed, 2 deselected, 1 warning in 35.86s` |
| **Live-Provider AI Tests** | `.\.venv\Scripts\python.exe -m pytest -m live_provider -v` | PASS | `2 passed, 110 deselected, 1 warning in 62.74s` (`test_live_provider_aegis_to_defense_e2e_and_injection`, `test_live_gemma_provider_inference_when_configured`) |
| **Frontend Lint & Typecheck** | `cd frontend; npm run lint; npm run typecheck` | PASS | ESLint clean, `tsc --noEmit` 0 errors |
| **Frontend Unit Tests** | `cd frontend; npm test` | PASS | `2 passed (2)`, `7 passed (7)` Vitest assertions |
| **Frontend Production Build** | `cd frontend; npm run build` | PASS | Vite production bundle built (`2.72s`) |
| **Frontend Playwright E2E** | `cd frontend; npx playwright test --workers=2` | PASS | `7 passed (10.3s)` (note: initial 6-worker parallel run had 1 transient auth-registration race on `cyber-range.spec.ts`, which passed on rerun and in full `--workers=2` run) |
| **Backend Formatting & Lint** | `.\.venv\Scripts\ruff.exe format --check ...; .\.venv\Scripts\ruff.exe check ...` | PASS | `33 files already formatted`, `All checks passed!` |
| **Backend Static Typecheck** | `.\.venv\Scripts\mypy.exe backend/app/aegis/ backend/app/intelligence/ backend/app/ai_security/ backend/app/api/routes_intelligence.py backend/app/api/routes_aegis.py backend/app/main.py` | PASS | `Success: no issues found in 31 source files` |
| **Architecture Docs Validation** | `make test-architecture` equivalent script | PASS | `OK: 13 diagrams, 0 broken links` |

---

## 2. Sprint 06 Specific Test Coverage

- `backend/tests/unit/test_sprint_06_detection_intel.py`:
  - `T1078`, `T1021`, `T1611` detection rules and enable/disable audit log (`set_rule_enabled`, `get_rule_audit_log`, `get_metrics`)
  - Bounded `0–100` `RiskScoringEngine` & `P1_CRITICAL`–`P4_LOW` tier assignment
  - `ThreatIntelligenceService` + `ThreatIntelCache` TTL, hit/miss stats, invalidation, and external provider fallback
  - MITRE ATT&CK coverage matrix (`8` techniques) and `ScopedSecurityContext` enrichment inside `<UNTRUSTED_TELEMETRY_DATA>`
- `backend/tests/e2e/test_sprint_06_advanced_detection_e2e.py`:
  - End-to-end ingestion of `T1078` + `T1021` + `T1611` telemetry with malicious IOC (`203.0.113.77`)
  - Incident correlation, `P1_CRITICAL` risk scoring, attack-chain grouping (`/api/v1/aegis/incidents/chain/{source_id}`)
  - RBAC enforcement (`viewer` vs `operator`) on `/api/v1/intelligence/*` and `/api/v1/aegis/incidents/{id}/status`
  - Domain C AI recommendation -> DDPS validation -> Human Approval persistence
