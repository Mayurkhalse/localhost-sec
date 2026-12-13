# Sprint 06.1 — Test & Verification Report

**Date:** 2026-12-14
**Environment:** Windows, `.venv` Python 3.11.0, PostgreSQL 16 (port 5433), Redis, Docker 29.9.3, hosted Gemini/Gemma API (`gemma-4-26b-a4b-it`).

## 1. Execution Results

| Check | Command | Status | Observed Output |
|---|---|---|---|
| **Sprint 06.1 Assurance Unit & E2E** | `.\.venv\Scripts\python.exe -m pytest backend/tests/unit/test_sprint_06_1_assurance.py backend/tests/e2e/test_sprint_06_1_assurance_e2e.py -v` | **PASS** | `7 passed, 1 warning in 6.84s` |
| **Full Non-Live Backend Regression** | `.\.venv\Scripts\python.exe -m pytest -m "not live_provider" -q` | **PASS** | `117 passed, 2 deselected, 1 warning in 35.98s` |
| **Live-Provider AI Suite** | `.\.venv\Scripts\python.exe -m pytest -m live_provider -v` | **PARTIAL / BLOCKED** | `1 passed, 1 failed, 117 deselected in 96.56s`: `test_live_gemma_provider_inference_when_configured` **PASSED**; `test_live_provider_aegis_to_defense_e2e_and_injection` **FAILED / BLOCKED** by upstream `HTTP 503` on `gemma-4-26b-a4b-it` (safely entered `DETERMINISTIC_FALLBACK`) |
| **Frontend Lint, Typecheck, Vitest, Build, Playwright** | `cd frontend; npm run lint; npm run typecheck; npm test; npm run build; npx playwright test --workers=2` | **PASS** | ESLint clean, `tsc --noEmit` clean, `7 passed` Vitest, Vite build `2.65s`, `7 passed (12.8s)` Playwright E2E |
| **Ruff Format & Lint** | `.\.venv\Scripts\ruff.exe format --check ...; .\.venv\Scripts\ruff.exe check ...` | **PASS** | `15 files already formatted`, `All checks passed!` |
| **Mypy Typecheck** | `.\.venv\Scripts\mypy.exe ...` | **PASS** | `Success: no issues found in 13 source files` |
| **Architecture Docs Validation** | `make test-architecture` Python validator | **PASS** | `OK: 13 diagrams, 0 broken links` |

## 2. CI Inspection

- `.github/workflows/ci.yml` was updated to include Sprint 06 modules (`backend/app/aegis/risk_scoring.py`, `backend/app/intelligence/{provider,cache,service}.py`, `backend/app/api/routes_intelligence.py`) in Ruff lint, Ruff format check, and Mypy.
- Remote GitHub Actions were **not** triggered in this session (local CI-equivalent commands executed instead).
