# Testing & Quality Assurance

**Status:** `IMPLEMENTED`

## Test Suites & Quality Gates
- **Backend (`backend/tests/` — 43 tests, 84.45% coverage):**
  - `test_redis_websocket.py` (5 tests: `fakeredis` Pub/Sub, multi-client queues, slow client overflow, >500-event regression, malformed JSON, WS disconnect cleanup).
  - `test_training_service.py` (5 tests: completion, duplicate start, idle stop, worker exception cleanup, bounded timeout retries, invalid transitions).
  - `test_metrics_service.py` (4 tests: real aggregation, empty/null handling, 404 unknown experiment, DB-backed aggregation).
  - `test_simulation_lifecycle.py` (4 tests: transition validation, idempotent stop, single `EvaluationResult` creation, cancel, hydration failure teardown).
  - Existing 25 tests across `test_api_endpoints.py`, `test_database_neo4j.py`, `test_docker_simulation_workers.py`, `test_e2e_acceptance.py`, `test_gemma_service.py`, `test_m1_parallel_simulation.py`.
- **Frontend (`frontend/src/__tests__/` — 7 tests):**
  - `api.test.ts` (4 tests: REST client, error handling, WS parsing, malformed JSON, reconnect & cleanup).
  - `dashboard.test.tsx` (3 tests: `Header` lifecycle buttons, `MetricsCards`/`BenchmarkTable` states, `App` WS updates & 404 resilience).
- **Static Checks:** `ruff check`, `ruff format --check`, `mypy` (Sprint 01 modules), `eslint src`, `tsc --noEmit`, `vite build`.
- **Config:** [pyproject.toml](../../pyproject.toml) (`fail_under = 55`), [Makefile](../../Makefile), [vitest.config.ts](../../frontend/vitest.config.ts), [eslint.config.js](../../frontend/eslint.config.js).
