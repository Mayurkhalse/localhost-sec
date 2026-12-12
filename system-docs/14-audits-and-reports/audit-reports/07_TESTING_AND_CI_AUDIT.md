# 07 — Testing and CI/CD Audit

---

## 1. Execution Status & Environment Note

- **Runtime Execution:** Attempted `python -m pytest backend/tests/ -v`; failed with `No module named pytest` in the host Python 3.11 environment, and no `.venv` directory exists in the workspace. Per audit rules (do not install dependencies), **all test findings below are from static inspection of the test files**, and runtime pass/fail status is **UNVERIFIED** in this session.
- **CI/CD Pipelines:** **None.** There is no `.github/workflows/`, `.gitlab-ci.yml`, or any CI configuration in the repository. The `Tests-25/25 Passing` badge in `README.md` is a static shields.io image, not a live CI badge.
- **Frontend Tests:** **None.** `frontend/package.json` has only `dev`, `build` (`tsc && vite build`), and `preview` scripts—zero unit tests (Vitest/Jest), zero E2E tests (Playwright/Cypress), and no linter (`eslint`).

---

## 2. Inventory of Backend Tests (`backend/tests/`)

There are **6 test files** containing **25 `def test_*` functions**:

| File | Test Count | Scope | What It Actually Verifies | Limitations / False Confidence |
|---|---:|---|---|---|
| `test_api_endpoints.py` | 7 | FastAPI `TestClient` | HTTP 200 & basic JSON keys for `/`, `/api/v1/environments`, `/scenarios`, `/training/*`, `/policy/*`, `/metrics/*`, `/experiments/*/report`, `/ws/v1/*`. | Calls `start`/`pause`/`resume`/`stop` on training without waiting for loop completion or checking telemetry/state changes. Accepts hardcoded report values as valid. |
| `test_database_neo4j.py` | 6 | SQLite `:memory:` + `EphemeralGraphManager` + API | 18+ table creation, `seed_database()`, `EphemeralGraphManager` BFS blast radius & teardown, `/api/mitre/*`, `/api/simulations/*`. | Uses in-memory SQLite (not real Postgres) and `EphemeralGraphManager` in-memory fallback (not real Neo4j unless running locally). Asserts hardcoded `0.985` from `routes_simulations.py`. |
| `test_docker_simulation_workers.py` | 2 | `worker_server.app` via `TestClient` | `/health`, `/reset`, `/step`, `/status`, and 400 on malformed action length. | Runs `worker_server` in-process via `TestClient`; **never tests `RemoteWorkerEnv` or `DockerEnvironmentManager` or real Docker containers**. |
| `test_e2e_acceptance.py` | 1 | 20-step E2E workflow | Seeds SQLite, steps `ParallelEnvironmentManager`, runs `PPOAgent.get_action`, tests `DDPS` with `auth_service_disabled=True`, saves/loads checkpoint, inserts `SimulationRun`/`EvaluationResult`, checks `/api/simulations/{id}/results` & WS. | Uses `DefensiveActionProposal` legacy aliases (`rollback_trigger`, etc.) that map to unrelated fields. Manually inserts `SimulationRun` & `EvaluationResult` into SQLite rather than running the real pipeline end-to-end. |
| `test_gemma_service.py` | 3 | `GemmaReasoningService` | Key dict keys exist, `GemmaAnalysisReport` schema, and presence of hardcoded words (`"collapsed"`, `"Adaptive DDPS"`) in template strings. | **False confidence:** Tests pass 100% offline because `GemmaReasoningService` never calls any API; does not test real Gemini/Gemma integration at all. |
| `test_m1_parallel_simulation.py` | 6 | M1 Acceptance Criteria (1–7) | 4-env creation & obs bounds, `PPOAgent.select_action`, `env_a` vs `env_c` divergence, checkpoint save/load determinism, `held_out_evaluation` seed determinism, DDPS rejection on `attempted_illegal_bypass=True` & cooldown jump. | **Does NOT test `PPOAgent.update()`** (the actual RL learning step!). `held_out_evaluation` determinism test passes trivially because `T1190`/`T1048` have no handlers in `NetworkDefenseEnv.step()`. |

---

## 3. Critical Coverage Gaps

1. **`PPOAgent.update()` is completely untested:** No test verifies advantage computation, PPO clipped loss, or gradient updates.
2. **Real PostgreSQL, Neo4j, Redis Pub/Sub, and Docker Compose are untested:** All tests fall back to SQLite `:memory:`, Python dict graphs, and in-memory buffers.
3. **WebSocket >500-event buffer wraparound bug is untested:** `test_websocket_telemetry_connection` only reads 1 message.
4. **`RemoteWorkerEnv` & `DockerEnvironmentManager` are untested:** Zero unit or integration tests cover HTTP client calls to workers or `docker compose` orchestration.
5. **Frontend is 100% untested:** Zero component, integration, or TypeScript lint checks in CI.
