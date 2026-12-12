# 01 — Repository Inventory

**Repository:** `localhost-sec` (BASTION X / AEGIS)  
**Audit Date:** 2026-12-11  
**Audit Mode:** Read-Only Static & Structural Inspection  

---

## 1. Root-Level Files & Directories

| Path | Type | Responsibility | Actively Used? | Notes |
|---|---|---|---|---|
| `README.md` | Doc | Project landing page, architecture overview, quickstart, API specs | Yes | Contains multiple inaccuracies vs. actual codebase (see `09_DOCUMENTATION_AND_DEVELOPER_EXPERIENCE.md`). |
| `LICENSE` | Legal | MIT License | Yes | Standard license file. |
| `.gitignore` | Config | Git ignore rules for Python, Node, `.env`, DB files | Yes | Explicitly un-ignores `frontend/dist/**` for zero-npm deployment. |
| `.env.example` | Config | Template for `LOCALHOST_KEY1..4`, `GEMMA_API_KEY`, Postgres, Neo4j, Redis | Yes | Safe template; no secrets committed. |
| `Dockerfile` | Infra | Python 3.10-slim image running `python -m backend.app.worker_server` | Yes (Compose) | Copies `backend/` and `system-docs/`, exposes port `8000`. |
| `docker-compose.yml` | Infra | Defines 7 services (`postgres`, `neo4j`, `redis`, `worker-a..d`) on `localhost-net` | Yes (Infra) | Workers run `worker_server.py` (FastAPI wrapping `NetworkDefenseEnv`), not real target microservices. |
| `run_m1_demo.py` | Script | Standalone 100-step "Black Sky" terminal benchmark & checkpoint saver | Standalone | Hardcodes `env_b_adaptive` actions (lines 73–80) and never calls `agent.update()`, saving untrained weights. |
| `assets/` | Assets | Contains `bastion-x-logo.svg` | Yes | Referenced in `README.md`. |
| `backend/` | Source | FastAPI orchestrator, RL/DDPS/simulation engine, DB models, MITRE importer, tests | Yes | Core backend package. |
| `frontend/` | Source | React 18 + TypeScript + Vite + Tailwind CSS dashboard + `server.js` + `dist/` | Yes | Built `dist/` is tracked in Git and mounted by `backend/app/main.py`. |
| `models/` | Artifacts | Contains `models/checkpoints/m1_ppo_policy.pt` (106,703 bytes) | Partial | Saved by `training_service.py` / `run_m1_demo.py`; never auto-loaded on startup for inference. |
| `system-docs/` | Docs | 6 architectural/design markdown specs (`context.md`, `MITRE.md`, `DATABASE_ARCHITECTURE.md`, `aegis_modular_defense.md`, `FRONTEND_INTEGRATION.md`, `README.md`) | Reference | Formal specs; several parts (e.g., Auth/RBAC, 18-table logging, live Gemma calls) are unimplemented. |
| `documentation/` | Docs | Contains `FRONTEND_INTEGRATION.md` | **Duplicate** | Exact byte-for-byte duplicate (SHA256 `6B4EA1BA88F36D1858CFBD3DB0299A5CBF6FAE0145A96F13A93B49CAFC99C23E`) of `system-docs/FRONTEND_INTEGRATION.md`. |

**Absent Infrastructure:**
- No `.github/workflows/` or CI/CD pipeline configuration exists.
- No Alembic / database migration directory exists (`Base.metadata.create_all` is used directly).
- No `.venv/` or lockfile for Python (`backend/requirements.txt` uses unpinned `>=` ranges).

---

## 2. Backend Inventory (`backend/`)

### 2.1 `backend/app/` — Orchestrator & Simulation Core

| File | Responsibility | Dependencies | Actively Used? | Key Observations |
|---|---|---|---|---|
| `main.py` | FastAPI entrypoint, lifespan DB init/seed, CORS, router mounting, `/dashboard` fallback HTML, static `frontend/dist` mount | `api/*`, `docker_manager`, `training_service`, `db/*` | **Yes** | Mounts `/assets` and serves `frontend/dist/index.html`; falls back to an inline HTML dashboard if `dist/` is absent. |
| `worker_server.py` | Containerized HTTP wrapper around a single `NetworkDefenseEnv` (`/health`, `/reset`, `/step`, `/observation`, `/status`) | `NetworkDefenseEnv`, `DefensiveActionProposal` | **Yes** (Docker/Tests) | Exposes Gymnasium `step`/`reset` over HTTP. |

### 2.2 `backend/app/api/` — REST & WebSocket Controllers

| File | Endpoints | Connected Services | Actively Used? | Notes |
|---|---|---|---|---|
| `__init__.py` | Re-exports 5 of 8 routers | `routes_environments`, `routes_scenarios`, `routes_training`, `routes_metrics`, `websocket_handler` | Partial | `routes_mitre`, `routes_simulations`, `routes_policy` are omitted from `__all__` and imported directly by `main.py`. |
| `routes_environments.py` | `GET /api/v1/environments`, `GET /{id}`, `POST ""`, `POST /{id}/reset`, `POST /{id}/start`, `POST /{id}/stop` | `docker_manager`, `httpx` | Partial | `POST ""`, `/{id}/start`, `/{id}/stop` are no-op stubs. Unused import: `ParallelEnvironmentManager`. |
| `routes_scenarios.py` | `GET /api/v1/scenarios`, `POST /api/v1/scenarios` | `ScenarioEngine` | Partial | `POST` is a no-op stub returning the payload without persistence. |
| `routes_training.py` | `POST /api/v1/training/start`, `POST /{id}/pause`, `resume`, `stop`, `GET /{id}/status` | `trainer_service`, `docker_manager` | **Yes** | `experiment_id` path param on `pause`/`resume`/`stop`/`status` is ignored (`trainer_service` is a single global run). |
| `routes_metrics.py` | `GET /api/v1/metrics/{id}`, `GET /api/v1/experiments/{id}/report` | `trainer_service`, `GemmaReasoningService` | **Yes** | `get_experiment_report` returns hardcoded `benchmark_summary` and calls Gemma with hardcoded metrics. |
| `routes_mitre.py` | `GET /api/mitre/techniques`, `GET /techniques/{id}`, `GET /coverage`, `POST /import` | PostgreSQL/SQLite (`get_db`), `import_container_techniques` | Backend-only | No frontend consumer. |
| `routes_simulations.py` | `POST /api/simulations/start`, `POST /{id}/stop`, `GET /{id}/results`, `GET /api/simulations` | `get_db`, `ephemeral_neo4j` | Backend-only | No frontend consumer. `stop` writes hardcoded `EvaluationResult` metrics. |
| `routes_policy.py` | `GET /api/v1/policy/metadata`, `GET /checkpoint`, `GET /actions` | `get_db`, `trainer_service` | Backend-only | No frontend consumer. `GET /actions` reads `ActionApproval` table, which is never populated at runtime. |
| `websocket_handler.py` | `WS /ws/v1/experiments/{experiment_id}` | `broker` (`in_memory_event_buffer`) | **Yes** | Polls `broker.in_memory_event_buffer` every 50ms; `experiment_id` param is not used to filter events; `ws_manager.broadcast` is never called. |

### 2.3 `backend/app/` — Domain Subpackages

| Directory | Files | Responsibility | Used By | Observations |
|---|---|---|---|---|
| `ddps/` | `policy_stack.py` | 5-stage action validation & cooldown/hysteresis (`DynamicDefensivePolicyStack`) | `NetworkDefenseEnv` | `attempted_illegal_bypass` is never passed by `NetworkDefenseEnv`; `OMEGA_1..5` are not enforced against real policy/state. |
| `environments/` | `network_defense_env.py`, `vector_manager.py`, `docker_manager.py`, `remote_worker_adapter.py` | Synthetic 14-dim/8-action Gymnasium env, 4-env wrapper, Docker Compose CLI wrapper, HTTP worker client | `training_service.py`, `worker_server.py`, `routes_environments.py` | Only 4 of 8 action dimensions affect simulation dynamics in `network_defense_env.py`. |
| `gemma/` | `service.py` | `GemmaReasoningService` (Domain C analysis) | `routes_metrics.py`, `run_m1_demo.py` | **Placeholder/Mock:** Reads `LOCALHOST_KEY1..4` / `GEMMA_API_KEY` into `self.keys` but **never makes any LLM/API call**; always returns `_synthesize_analysis()` template strings. |
| `orchestrator/` | `training_service.py` | Background-thread PPO training loop (`CentralTrainingService`) | `routes_training.py`, `routes_metrics.py`, `routes_policy.py` | Runs in a daemon thread; broadcasts telemetry to `broker`, saves `m1_ppo_policy.pt`. |
| `rl/` | `ppo_agent.py` | PyTorch `ActorCriticNetwork` (14→64→64→8×3) + `PPOAgent` with GAE & clipped loss | `training_service.py`, `run_m1_demo.py` | Coherent PPO implementation; checkpoint load/save works. |
| `scenarios/` | `incident_engine.py` | `ScenarioEngine` (`black_sky`, `held_out_evaluation`, `quiescent`) | `NetworkDefenseEnv`, `routes_scenarios.py` | Disconnected from PostgreSQL `attack_scenarios` table seeded by `seed.py`. |
| `schemas/` | `models.py` | Pydantic v2 models (`NodeState`, `DefensiveActionProposal`, `DDPSValidationResult`, `SyntheticIncidentEvent`, `TelemetryRecord`, `EvaluationMetrics`) | `NetworkDefenseEnv`, `ddps`, `scenarios`, `topology` | `DefensiveActionProposal` includes an alias map to reconcile mismatched field names across tests/routes. |
| `telemetry/` | `redis_broker.py` | `RedisTelemetryBroker` with 500-event `in_memory_event_buffer` fallback | `training_service.py`, `websocket_handler.py` | Publishes to Redis if reachable, but `websocket_handler.py` only reads `in_memory_event_buffer`, never subscribing to Redis Pub/Sub. |
| `topology/` | `network_graph.py` | 8-node canonical topology & allowlist edges (`NetworkTopology`) | `NetworkDefenseEnv`, `seed.py` | Clean, minimal graph model; `is_communication_allowed` is never called during `NetworkDefenseEnv.step()`. |

### 2.4 `backend/db/`, `backend/mitre/`, `backend/tests/`

| Directory | Files | Responsibility | Observations |
|---|---|---|---|
| `backend/db/` | `postgres.py`, `models.py`, `neo4j_ephemeral.py`, `seed.py` | SQLAlchemy engine (+ SQLite `:memory:` fallback), 20 ORM classes (18+ tables), Neo4j async driver (+ in-memory BFS fallback), seeder | **13 of 20 ORM models** are never written to at runtime. `seed.py` uses `ENV-A..D` and `auth_svc`/`edge_gw` IDs that mismatch `NetworkTopology` (`auth_service`/`edge_gateway`) and `vector_manager.py` (`env_a_baseline..`). |
| `backend/mitre/` | `importer.py`, `aegis-mapping.json`, `data/enterprise-attack.json` | Parses STIX 2.1 `Containers` techniques into `MitreTechnique` & `MitreMapping` | `enterprise-attack.json` is 25,547 bytes (subset/snapshot). |
| `backend/tests/` | 6 test files (25 `def test_*` functions) | API, DB/Neo4j, worker server, E2E, Gemma, M1 acceptance tests | Cannot run in current environment (`pytest` not installed). Several tests assert hardcoded/mocked behavior (e.g., `test_gemma_service.py`, `test_database_neo4j.py`). |

---

## 3. Frontend Inventory (`frontend/`)

| Path | Responsibility | Backend Integration | Observations |
|---|---|---|---|
| `package.json`, `vite.config.ts`, `tsconfig.json`, `tailwind.config.js`, `postcss.config.js` | React 18 + Vite 5 + TypeScript 5 + Tailwind CSS 3 build & dev proxy (`/api`, `/ws` → `:8000`) | Proxy config | `noUnusedLocals: false` in `tsconfig.json`. |
| `server.js` | Node.js ES module static server for `dist/` + HTTP/WS reverse proxy to `:8000` | Proxies `/api`, `/health`, `/docs`, `/openapi.json`, WS upgrades | Standalone alternative to FastAPI static serving. |
| `dist/` | Pre-built production SPA bundle | Served by `main.py` or `server.js` | Tracked in Git. |
| `src/App.tsx` | Root state, WebSocket subscription, tab routing, simulation start/stop | `fetchExperimentReport`, `fetchTrainingStatus`, `startSimulation`, `stopSimulation`, `subscribeToTelemetry` | Initializes state with hardcoded Black Sky numbers (`39.8`, `98.2`, `96.5`, `74.8`). Hardcodes `use_docker: false`, `max_episodes: 2`, `steps_per_episode: 50`. |
| `src/services/api.ts` | REST fetch helpers & WebSocket reconnect client | `/api/v1/*`, `/ws/v1/experiments/{id}` | `fetchEnvironments()` and `fetchScenarios()` are defined but **never called**. |
| `src/types.ts` | TypeScript interfaces matching backend payloads | — | Cleanly typed, except `latest_training_metric?: any`. |
| `src/components/Header.tsx` | Top bar, Run/Stop buttons, Env/Scenario selectors | Triggers `onRunSimulation` / `onStopSimulation` | "Black Sky CI/CD benchmark" pill and "Policy Focus" dropdown are static. |
| `src/components/Sidebar.tsx` | Left nav across 7 tabs | None | "Workspace" dropdown and "Workspace settings" are non-functional UI. |
| `src/components/MetricsCards.tsx` | 4 KPI summary cards | Props from `App.tsx` | Live-updated via WebSocket. |
| `src/components/InstanceCards.tsx` | 4 parallel instance cards | Props from `App.tsx` | `env_c` MTTC (`0.0s`) and `env_d` MTTC (`6.0s`) and status strings are hardcoded. |
| `src/components/AvailabilitySection.tsx` | Horizontal bar chart + DDPS invariant card | Props from `App.tsx` | `invariantViolations` prop defaults to `0` and is never passed from `App.tsx`. |
| `src/components/BenchmarkTable.tsx` | 4-row comparative table | Props from `App.tsx` | `env_c` RDI (`3.5`), `env_d` MTTC (`6.0s`) and RDI (`25.2`) are hardcoded. |
| `src/components/BenchmarkVisualizations.tsx` | 4 mini bar-chart panels | Props from `App.tsx` | Same hardcoded `env_c`/`env_d` MTTC & RDI values. |
| `src/components/DefenceProcessComparison.tsx` | Static vs. Adaptive 4-step process cards | Props from `App.tsx` | Mostly static narrative with 5 interpolated metrics. |
| `src/components/ThreeDomains.tsx` | Static 3-card Domain A/B/C explainer | None | Purely static marketing/architecture card. |
| `src/components/ScenarioAttacks.tsx` | Static 3-card attack vector explainer | None | Purely static card. |
| `src/components/SimulationsView.tsx` | 8-node topology & node inspector tab | Props (`currentStep`, `simTime`) | **Static/Mock:** All 8 node metrics (`cpu`, `mem`, `latency`, `req`, `status`) are hardcoded. |
| `src/components/PolicyStackView.tsx` | 8-control DDPS level visualizer | `enforcedPolicy` prop | Live-updates when `enforcedPolicy` arrives via WS; falls back to hardcoded strict levels. |
| `src/components/CyberRangeView.tsx` | Docker container status grid | None | **Static/Mock:** All 5 containers hardcoded as `Running`. Never calls `/api/v1/environments`. |
| `src/components/AiReasoningView.tsx` | Gemma 4 analysis display | `report?.gemma_ai_explanation` | Displays backend's template-generated report (or hardcoded default if offline). |
| `src/components/InstanceDetailModal.tsx` | 4-tab modal (Protocols, Topology, Timeline, Invariants) | `availability`, `blastRadius`, `containment`, `rdi`, `simTime`, `step` | `enforcedPolicy` prop is unused; protocol stack, node states, and timeline are hardcoded text. |
| `src/components/TerminalCLI.tsx` | Docked interactive terminal console | `onStartSimulation`, `onStopSimulation`, `report`, metrics | `start`, `stop`, `instances`, `inspect`, `gemma` use live props/callbacks; `protocols`, `topology`, `scenarios` print hardcoded text. `enforcedPolicy` prop is unused. |

---

## 4. Identified Fragmentation, Dead Code & Naming Inconsistencies

1. **Duplicate Documentation:** `documentation/FRONTEND_INTEGRATION.md` is an exact duplicate of `system-docs/FRONTEND_INTEGRATION.md`.
2. **Environment ID Split:**
   - PostgreSQL (`seed.py`, `routes_simulations.py`): `ENV-A`, `ENV-B`, `ENV-C`, `ENV-D`
   - RL/Docker/Frontend (`vector_manager.py`, `docker_manager.py`, `App.tsx`): `env_a_baseline`, `env_b_adaptive`, `env_c_hardened`, `env_d_experimental`
3. **Node ID Split:**
   - `NetworkTopology` (`network_graph.py`) & `CANONICAL_TOPOLOGY_TEMPLATE`: `edge_gateway`, `auth_service`, `app_gateway`, `application_service`, `ci_runner`, `internal_service`, `database`, `admin_service`
   - `seed.py` `AttackScenario.target_service`: `auth_svc`, `edge_gw`, `runner`, `app_svc`, `app_gw` (breaks Neo4j `MATCH` in `routes_simulations.py`).
4. **Scenario Split:**
   - `ScenarioEngine` (`incident_engine.py`) & `routes_scenarios.py`: `black_sky`, `held_out_evaluation`, `quiescent`
   - `seed.py` `AttackScenario`: `brute_force`, `bounded_http_load`, `container_discovery`, `service_discovery`, `synthetic_session_replay`
5. **Action Space Naming Split:**
   - `DefensiveActionProposal` (`schemas/models.py`): `edge_rate_limit_level`, `connection_limit_level`, `app_quota_level`, `auth_throttle_level`, `app_concurrency_level`, `segmentation_mode`, `egress_limit_level`, `workload_priority_level`
   - `routes_policy.py`: `edge_rate_limit`, `auth_throttle`, `app_rate_limit`, `session_ttl`, `isolate_compromised`, `block_lateral`, `privilege_lockdown`, `rollback_trigger`
   - `README.md`: `Edge Rate Limiting`, `Edge IP Blacklisting`, `Auth Throttle Level`, `MFA Challenge Level`, `Runner CPU/Memory Limit`, `Runner Network Isolation`, `DB Connection Pool Cap`, `DB Query Timeout`
6. **Unused / Dead Code:**
   - `frontend/src/services/api.ts`: `fetchEnvironments()`, `fetchScenarios()` never called.
   - `backend/app/api/routes_environments.py`: `ParallelEnvironmentManager` imported, never used.
   - `backend/app/api/websocket_handler.py`: `ws_manager.broadcast()` defined, never called.
   - `backend/app/topology/network_graph.py`: `is_communication_allowed()` defined, never called in simulation loop.
   - `backend/app/gemma/service.py`: `api_key` retrieved, never used.
   - `InstanceDetailModal.tsx` & `TerminalCLI.tsx`: `enforcedPolicy` prop accepted, never used.
