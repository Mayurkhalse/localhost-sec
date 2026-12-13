# Sprint 07 — Test & Verification Report

**Date:** 2026-12-14

| Check | Command | Outcome | Details |
|---|---|---|---|
| **Sprint 07 Unit & E2E** | `.\.venv\Scripts\python.exe -m pytest backend/tests/unit/test_sprint_07_hunting_and_behavioral.py backend/tests/e2e/test_sprint_07_workflows_e2e.py -v` | **PASS** | `4 passed, 1 warning in 6.70s` |
| **CI Unit-Only Suite (No Postgres)** | `.\.venv\Scripts\python.exe -m pytest backend/tests/ -m "not integration and not e2e and not live_provider" -q` | **PASS** | `93 passed, 32 deselected, 1 warning in 19.32s` |
| **Full Non-Live Backend Regression** | `.\.venv\Scripts\python.exe -m pytest -m "not live_provider" -q` | **PASS** | `122 passed, 3 deselected, 1 warning in 37.34s` |
| **Frontend Lint, Typecheck, Vitest, Build** | `cd frontend; npm run lint; npm run typecheck; npm test; npm run build` | **PASS** | ESLint/tsc clean; `7` Vitest passed; Vite build `2.69s` |
| **Frontend Playwright E2E** | `cd frontend; npx playwright test --workers=2` | **PASS** | `8 passed (11.4s)` (including `investigations.spec.ts`) |
| **Ruff & Mypy** | `ruff format --check`, `ruff check`, `mypy` | **PASS** | `13 files already formatted`, `All checks passed!`, `Success: no issues found in 10 source files` |
| **Live AI Provider** | Inherited from Sprint 06.2 (`gemma-4-26b-a4b-it`) | **PASS** | `3/3` consecutive `AI_INFERENCE` runs verified prior to Sprint 07 (`152.13s`); not re-run during Sprint 07 |
| **Remote GitHub Actions CI** | Not triggered | **OUTSTANDING** | Requires pushing commits to `main` |
