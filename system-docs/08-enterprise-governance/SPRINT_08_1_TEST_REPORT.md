# Sprint 08.1 — Test & Verification Report

**Date:** 2026-12-14

| Check | Command | Outcome | Observed Counts / Notes |
|---|---|---|---|
| **Sprint 08.1 3-Tenant & Revocation Assurance** | `.\.venv\Scripts\python.exe -m pytest backend/tests/e2e/test_sprint_08_1_security_assurance.py -v` | **PASS** | `1 passed, 1 warning in 6.62s` |
| **CI Unit-Only Suite (No Postgres)** | `.\.venv\Scripts\python.exe -m pytest backend/tests/ -m "not integration and not e2e and not live_provider" -q` | **PASS** | `93 passed, 36 deselected, 1 warning in 20.81s` |
| **Full Non-Live Backend Regression** | `.\.venv\Scripts\python.exe -m pytest -m "not live_provider" -q` | **PASS** | `125 passed, 4 deselected, 1 warning in 42.08s` |
| **Frontend Lint, Typecheck, Vitest, Build** | `cd frontend; npm run lint; npm run typecheck; npm test; npm run build` | **PASS** | ESLint/tsc clean, `7 passed` Vitest (`2.56s`), Vite build (`2.75s`) |
| **Frontend Playwright E2E** | `cd frontend; npx playwright test --workers=2` | **PASS** | `9 passed (7.8s)` |
| **Ruff & Mypy** | `ruff format`, `ruff check`, `mypy` | **PASS** | `All checks passed!`, `Success: no issues found in 6 source files` |
| **Architecture Docs & Mermaid** | `make test-architecture` Python validator | **PASS** | `OK: 14 diagrams, 0 broken links` |
| **Bandit Security CLI** | `bandit` | **NOT INSTALLED** | Not installed in `.venv` |
| **Remote GitHub Actions CI** | Pending push of Sprint 08 + 08.1 commits | **OUTSTANDING** | Not pushed automatically |
