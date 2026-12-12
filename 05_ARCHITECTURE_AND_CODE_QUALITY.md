# 05 — Architecture and Code Quality Audit

---

## 1. Architecture Assessment

### 1.1 Dual-Track Architectural Fragmentation
The repository exhibits **two largely disconnected architectures** merged together:
1. **Track A (Live Simulation / RL Loop):** `CentralTrainingService` → `ParallelEnvironmentManager` / `RemoteWorkerEnv` → `NetworkDefenseEnv` + `PPOAgent` + `DynamicDefensivePolicyStack` → `RedisTelemetryBroker` (in-memory buffer) → `WS /ws/v1/experiments/{id}` → React Overview/PolicyStack/Terminal.
2. **Track B (AEGIS Hybrid DB / MITRE / Neo4j):** `backend/db/models.py` (18+ tables) + `backend/mitre/importer.py` + `backend/db/neo4j_ephemeral.py` → `routes_mitre.py` & `routes_simulations.py` (with zero frontend consumers and zero integration with `CentralTrainingService` or `NetworkDefenseEnv`).

### 1.2 Layer Boundaries & Coupling
- **Positive:** `NetworkDefenseEnv`, `PPOAgent`, `DynamicDefensivePolicyStack`, and `ScenarioEngine` are cleanly separated with clear responsibilities and Pydantic v2 contracts (`schemas/models.py`).
- **Negative:**
  - `routes_metrics.py` directly instantiates `GemmaReasoningService()` at module import time and hardcodes benchmark results.
  - `CentralTrainingService` is a global singleton (`trainer_service`) with a single `active_experiment_id`, yet `routes_training.py` and `routes_metrics.py` accept `{experiment_id}` path parameters as if multi-tenant/multi-experiment isolation existed.
  - `backend/app/main.py` embeds a 112-line fallback HTML/JS dashboard string inside `embedded_dashboard()` alongside serving `frontend/dist/index.html` and `frontend/index.html`.

### 1.3 Scalability & Concurrency
- `CentralTrainingService` runs `_training_loop` in a single daemon `threading.Thread` with `time.sleep(0.02)` per step.
- `broker.in_memory_event_buffer` is an unbounded-per-consumer Python `list` capped at 500 items via `pop(0)`, mutated from the background training thread while `websocket_handler.py` reads `len(buffer)` and slices it from the async event loop without a lock (`last_sent_count` breaks if `pop(0)` shifts indices once >500 events accumulate!).
- `DockerEnvironmentManager.check_worker_health()` makes 4 sequential synchronous `httpx.Client` calls inside FastAPI route handlers (`routes_environments.py`).

---

## 2. Code Quality Findings

| Category | Evidence | Impact |
|---|---|---|
| **Duplicate Logic / Files** | `documentation/FRONTEND_INTEGRATION.md` is an exact SHA256 duplicate of `system-docs/FRONTEND_INTEGRATION.md`. | Maintenance drift risk. |
| **Dead Imports & Unused Props** | `routes_environments.py:12` imports `ParallelEnvironmentManager` (unused). `InstanceDetailModal.tsx:43` and `TerminalCLI.tsx:67` accept `enforcedPolicy` (unused). `frontend/src/services/api.ts` defines `fetchEnvironments` and `fetchScenarios` (never called). `websocket_handler.py:45` creates `ws_manager` (`broadcast()` never called). | Confuses developers about what is actually wired. |
| **Action Schema Aliasing Hack** | `DefensiveActionProposal.__init__` (`schemas/models.py:41-59`) maps 8 legacy names (`edge_rate_limit`, `rollback_trigger`, etc.) to 8 different field names (`edge_rate_limit_level`, `connection_limit_level`, etc.). Notably, `rollback_trigger` is mapped to `connection_limit_level` and `session_ttl` to `app_concurrency_level`—semantically unrelated! | Silent semantic corruption when tests or callers use the aliases (`test_e2e_acceptance.py:109-120`). |
| **Hardcoded UI & API Data** | `routes_metrics.py:47-52`, `routes_simulations.py:144-153`, `SimulationsView.tsx`, `CyberRangeView.tsx`, `InstanceDetailModal.tsx`, `BenchmarkTable.tsx` (`env_c`/`env_d` MTTC/RDI), `BenchmarkVisualizations.tsx`. | Masks missing backend integrations behind convincing static numbers. |
| **Inconsistent Naming** | `ENV-A..D` vs `env_a_baseline..env_d_experimental`; `auth_svc` vs `auth_service`; `aegis` vs `bastion-x` vs `localhost`. | Breaks cross-module lookups (e.g., Neo4j `MATCH` in `routes_simulations.py`). |
| **Broad Exception Swallowing** | `postgres.py:43,74,89`, `neo4j_ephemeral.py:55,80,124,163,201,247,307`, `routes_policy.py:93`, `routes_environments.py:77` silently catch `Exception` and fall back or return empty lists without logging. | Hides real configuration, SQL, or Neo4j errors in production. |

---

## 3. Data Management & Schema Audit

- **Over-Engineered Schema:** `backend/db/models.py` defines 20 SQLAlchemy classes (18+ tables), but **only 7 tables** are ever read or written in application code (`environments`, `mitre_catalog_versions`, `mitre_techniques`, `mitre_mappings`, `attack_scenarios`, `simulation_runs`, `evaluation_results`, plus one-time seed of `users`/`roles`/`user_roles`).
- **No Migrations:** Uses `Base.metadata.create_all()` in `lifespan()`. Schema changes require dropping/recreating tables.
- **Silent SQLite `:memory:` Fallback:** `postgres.py:64-82` (`get_db()`) catches `OperationalError` and silently yields an ephemeral in-memory SQLite session, meaning data written in one request may vanish or diverge from Postgres without any error response.
- **Timestamp Deprecation:** `models.py` and `routes_simulations.py` use `datetime.utcnow` (deprecated in Python 3.12+).

---

## 4. Performance & Resource Management

- **WebSocket Buffer Bug (`redis_broker.py:66-67` & `websocket_handler.py:58-80`):** Once `in_memory_event_buffer` reaches 500 items, `pop(0)` keeps `len(buffer) == 500`, so `current_count > last_sent_count` (`500 > 500`) becomes **`False` permanently**! Any WebSocket client connected across >500 events stops receiving live telemetry forever.
- **Blocking Sync HTTP in Async/Sync Handlers:** `docker_manager.check_worker_health()` runs 4 sequential HTTP requests (up to 0.6s total) synchronously.
- **Unclosed `httpx.Client`:** `RemoteWorkerEnv` creates `httpx.Client` in `__init__` (`remote_worker_adapter.py:42`), and `CentralTrainingService` never calls `.close()` on `self.remote_workers` when training stops or restarts.
- **PyTorch Checkpoint Loading:** `load_checkpoint` (`ppo_agent.py:244`) calls `torch.load(filepath, map_location=self.device)` without `weights_only=True`.
