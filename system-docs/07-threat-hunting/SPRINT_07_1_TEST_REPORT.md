# Sprint 07.1 — Test & Verification Report

**Date:** 2026-12-14

| Check | Scope | Result | Observed Output |
|---|---|---|---|
| Remote GitHub Actions (`49154492441` on `4490bfb` / `v0.7.0`) | All 7 CI jobs | **PASS** | All 7 jobs `completed success` (Optional Live AI skipped when secret absent) |
| Neo4j + PostgreSQL Restart Recovery (`test_sprint_07_1_assurance_e2e.py`) | Live Neo4j `7688`, PostgreSQL `5433`, Redis `6380` | **PASS** | `1 passed in 6.24s` (idempotency, fallback, recovery, 9-table reload, cleanup) |
| Live Domain C AI Investigation (`test_sprint_07_1_live_ai_e2e.py`) | Hosted `gemma-4-26b-a4b-it` | **PASS (`AI_INFERENCE`)** | `1 passed in 89.98s` (prompt-injection fenced, severity preserved) |
| Full Non-Live Backend Regression (`-m "not live_provider"`) | All unit, integration, Docker, PostgreSQL, Redis, Neo4j, E2E | **PASS** | `123 passed, 4 deselected, 1 warning in 54.74s` |
| Frontend (`lint`, `typecheck`, `vitest`, `build`, `playwright --workers=2`) | Full UI & E2E | **PASS** | ESLint/tsc clean, `7` Vitest passed, Vite build `3.84s`, `8` Playwright passed (`19.0s`) |
| Ruff & Mypy | `attack_graph.py` + Sprint 07.1 tests | **PASS** | Formatted, `All checks passed!`, `Success: no issues found in 1 source file` |
| Architecture Docs & Mermaid | `system-docs/` | **PASS** | `OK: 14 diagrams, 0 broken links` |
