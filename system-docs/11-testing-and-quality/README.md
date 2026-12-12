# Testing & Quality Assurance

**Status:** `IMPLEMENTED` (Unit, PostgreSQL 16 Integration, Domain A, Backend/Docker E2E, and Playwright Browser E2E)

## Test Suites & Quality Gates
- **Backend Unit & Domain A (`backend/tests/`):**
  - Sprint 01 reliability: `test_redis_websocket.py`, `test_training_service.py`, `test_metrics_service.py`, `test_simulation_lifecycle.py`.
  - Sprint 02 Domain A: `test_domain_a_env.py`, `test_scenarios_t1190_t1048.py`, `test_ddps_invariants_rollback.py`, `test_ppo_agent.py`, `test_persistence_e2e.py`.
  - Sprint 02.1 PostgreSQL 16 Integration: `test_postgres_persistence.py`.
  - Sprint 04 / 04.2 / 04.3 Domain C AI Security: `unit/test_ai_provider.py` (retry/backoff/`401`/`404`/circuit-breaker/concurrency), `unit/test_ai_evaluation_accounting.py` (provenance separation & `N/A` live metrics), `unit/test_ai_context_prompt.py`, `unit/test_ai_grounding.py`, `integration/test_ai_security_api.py`, `e2e/test_ai_security_workflow.py`.
- **Backend & Docker E2E (`backend/tests/e2e/` — 10+ modules):**
  - `test_cyber_range_lifecycle.py`, `test_container_orchestration.py`, `test_attack_execution.py`, `test_telemetry_pipeline.py`, `test_aegis_detection_response.py`, `test_defense_enforcement.py`, `test_persistence_workflow.py`, `test_human_approval.py`, `test_container_cleanup.py`, `test_failure_recovery.py`.
  - Unimplemented Sprint 03 workflows (`AEGIS DetectionEngine`, `Human Approval API`, `Domain B per-run cyber-range API & Auth`) are explicitly marked `xfail` rather than silently skipped.
- **Frontend Unit (`frontend/src/__tests__/`):** `api.test.ts`, `dashboard.test.tsx` (7 Vitest tests).
- **Frontend Playwright E2E (`frontend/e2e/`):** `dashboard.spec.ts`, `cyber-range.spec.ts`, `simulation-lifecycle.spec.ts`, `defense-response.spec.ts` (executed against live FastAPI + built `frontend/dist/`).
- **Commands (`Makefile`):** `make test-unit`, `make test-integration`, `make test-e2e`, `make test-security`, `make test-all`, `make test-architecture`.
- **Config:** [pyproject.toml](../../pyproject.toml) (`fail_under = 55`), [Makefile](../../Makefile), [playwright.config.ts](../../frontend/playwright.config.ts), [vitest.config.ts](../../frontend/vitest.config.ts).
