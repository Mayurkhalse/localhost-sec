# 02 — Complete Feature Catalog

This catalog enumerates every user-facing, API, simulation, database, and system-level feature discovered in `localhost-sec` (BASTION X), broken down into individual sub-features and evaluated against actual code paths.

---

## Feature 1: Parallel Cyber-Resilience Simulation Engine (Domain A)

### 1.1 Synthetic Network & Topology Simulation (`NetworkDefenseEnv` + `NetworkTopology`)
- **Purpose:** Simulate an 8-node enterprise network under concurrent multi-stage attacks at discrete 1s ticks, producing a 14-dim observation vector and multi-objective reward.
- **Intended User/System:** RL Training Loop, `worker_server.py`, `run_m1_demo.py`.
- **Entry Point:** `NetworkDefenseEnv.reset()` / `step()` (`backend/app/environments/network_defense_env.py`).
- **Frontend:** Indirectly displayed via WebSocket telemetry in `MetricsCards.tsx`, `InstanceCards.tsx`, `AvailabilitySection.tsx`, `BenchmarkTable.tsx`, `BenchmarkVisualizations.tsx`.
- **Backend:** Pure-Python mathematical state equations in `NetworkDefenseEnv.step()` updating `NetworkTopology` node health/CPU/latency.
- **Database Interaction:** None.
- **External Dependencies:** `gymnasium`, `numpy`.
- **Internal Dependencies:** `NetworkTopology`, `ScenarioEngine`, `DynamicDefensivePolicyStack`, `schemas.models`.
- **Error Handling:** Coerces non-list/ndarray actions to `[0]*8`; asserts 8-element length in `DefensiveActionProposal.from_list`.
- **Security Considerations:** Deterministic synthetic math only; no real network or container execution.
- **Existing Test Coverage:** `test_m1_parallel_simulation.py` (Criteria 1, 3, 4, 6), `test_e2e_acceptance.py`.
- **Actual Status:** **PARTIALLY COMPLETE** (only 4 of 8 action heads affect state; `is_communication_allowed` unused; purely synthetic math).

### 1.2 4-Way Parallel Environment Orchestration (`ParallelEnvironmentManager`)
- **Purpose:** Run 4 isolated tracks (`env_a_baseline`, `env_b_adaptive`, `env_c_hardened`, `env_d_experimental`) simultaneously on identical attack scenarios.
- **Entry Point:** `ParallelEnvironmentManager` (`backend/app/environments/vector_manager.py`).
- **Backend:** Synchronous loop over 4 `NetworkDefenseEnv` instances; `env_a` overrides actions to `[0]*8`, `env_c` overrides to `[2]*8`, `env_b` and `env_d` accept agent actions.
- **Database Interaction:** None.
- **Existing Test Coverage:** `test_m1_parallel_simulation.py`, `test_e2e_acceptance.py`.
- **Actual Status:** **COMPLETE** (for in-process synthetic execution).

### 1.3 Synthetic Attack Scenario Engine (`ScenarioEngine`)
- **Purpose:** Emit time-windowed MITRE ATT&CK incident events (`black_sky`, `held_out_evaluation`, `quiescent`).
- **Entry Point:** `ScenarioEngine` (`backend/app/scenarios/incident_engine.py`), `GET /api/v1/scenarios`.
- **Backend:** Hardcoded campaign lists in `_build_black_sky_campaign()` and `_build_held_out_evaluation_campaign()`.
- **Database Interaction:** None (disconnected from `attack_scenarios` table in `backend/db/seed.py`).
- **Existing Test Coverage:** `test_api_endpoints.py::test_scenarios_endpoints`, `test_m1_parallel_simulation.py`.
- **Actual Status:** **COMPLETE** for hardcoded scenarios; **NOT IMPLEMENTED** for dynamic/custom scenario registration (`POST /api/v1/scenarios` is a stub).

---

## Feature 2: Shared-Policy PPO Reinforcement Learning

### 2.1 Actor-Critic Network & PPO Training Update (`PPOAgent`)
- **Purpose:** Train a shared MultiDiscrete PyTorch Actor-Critic policy (`14` obs → `64→64` Tanh → `8×3` heads + Critic) using GAE and clipped surrogate loss.
- **Entry Point:** `PPOAgent.select_action()`, `record_transition()`, `update()` (`backend/app/rl/ppo_agent.py`).
- **Backend:** Invoked by `CentralTrainingService._training_loop()`.
- **Database Interaction:** None (`TrainingRun` and `RLAction` ORM tables exist in `backend/db/models.py` but are never written to).
- **External Dependencies:** `torch`, `numpy`.
- **Existing Test Coverage:** `test_m1_parallel_simulation.py` (inference), `test_e2e_acceptance.py` (inference + checkpoint). Note: `PPOAgent.update()` is **not directly unit-tested** in any test file.
- **Actual Status:** **UNVERIFIED / PARTIALLY COMPLETE** (code is coherent, but `update()` has no dedicated unit test and `run_m1_demo.py` bypasses RL action selection for `env_b_adaptive`).

### 2.2 Policy Checkpoint Persistence & Metadata
- **Purpose:** Save/load `m1_ppo_policy.pt` and expose model metadata via API.
- **Entry Point:** `PPOAgent.save_checkpoint()` / `load_checkpoint()`, `GET /api/v1/policy/checkpoint`, `GET /api/v1/policy/metadata`.
- **Backend:** Saves to `models/checkpoints/m1_ppo_policy.pt` at the end of each training episode. Never auto-loaded on `CentralTrainingService.__init__()`.
- **Existing Test Coverage:** `test_m1_parallel_simulation.py::test_criterion_5_checkpoint_save_and_load`, `test_api_endpoints.py::test_policy_metadata_and_checkpoint_endpoints`.
- **Actual Status:** **PARTIALLY COMPLETE** (save/load works, but metadata in `routes_policy.py` uses mismatched action head names vs. `DefensiveActionProposal`).

### 2.3 Background Training Orchestrator (`CentralTrainingService`)
- **Purpose:** Run multi-episode PPO training in a background thread without blocking FastAPI, with start/pause/resume/stop controls.
- **Entry Point:** `POST /api/v1/training/start`, `POST /{id}/pause`, `resume`, `stop`, `GET /{id}/status`.
- **Frontend:** `Header.tsx` ("Run simulation" / "Stop simulation"), `TerminalCLI.tsx` (`start` / `stop`).
- **Backend:** `CentralTrainingService` (`backend/app/orchestrator/training_service.py`) uses `threading.Thread` + `threading.Lock` + `threading.Event`.
- **Error Handling:** Minimal; if `_training_loop` raises (e.g., unreachable Docker worker in `docker_remote` mode), `self.is_running` remains `True` permanently because there is no `try/finally` around the loop!
- **Existing Test Coverage:** `test_api_endpoints.py::test_training_lifecycle_endpoints`.
- **Actual Status:** **PARTIALLY COMPLETE** (works in-process, lacks `try/finally` error recovery, ignores `experiment_id` on control endpoints, has no pause/resume UI).

---

## Feature 3: Dynamic Defensive Policy Stack (DDPS)

### 3.1 5-Stage Guardrail Pipeline & Security Invariants ($\Omega$)
- **Purpose:** Validate RL-proposed actions through Schema, Bounds, Security Invariants ($\Omega_1$–$\Omega_5$), Hysteresis/Cooldown, and Enforcement/Audit Log.
- **Entry Point:** `DynamicDefensivePolicyStack.validate_and_enforce()` (`backend/app/ddps/policy_stack.py`).
- **Frontend:** `PolicyStackView.tsx`, `AvailabilitySection.tsx`, `InstanceDetailModal.tsx` (Invariants tab).
- **Backend:** Called on every step in `NetworkDefenseEnv.step()`.
- **Database Interaction:** None (`ActionApproval`, `SecurityViolation`, `DefenseAction`, `DefencePolicy` ORM tables are never populated).
- **Existing Test Coverage:** `test_m1_parallel_simulation.py::test_criterion_7_ddps_invariant_rejection`, `test_e2e_acceptance.py`.
- **Actual Status:** **PARTIALLY COMPLETE** (cooldown/hysteresis works; however `attempted_illegal_bypass` is never passed in real simulation steps, `OMEGA_1..5` are not actually checked against network state, and `GET /api/v1/policy/actions` always returns empty because DB tables are never written).

---

## Feature 4: Containerized Cyber-Range (Domain B)

### 4.1 Docker Worker Server & Remote Adapter (`worker_server.py`, `RemoteWorkerEnv`, `DockerEnvironmentManager`)
- **Purpose:** Run 4 isolated Docker containers (`worker-a..d`) exposing `/health`, `/reset`, `/step`, `/observation`, `/status`, orchestrated via `docker-compose.yml`.
- **Entry Point:** `docker compose up -d`, `POST /api/v1/training/start` with `use_docker=true`, `GET /api/v1/environments`.
- **Frontend:** `CyberRangeView.tsx` (completely hardcoded static list; does not call backend). `App.tsx` hardcodes `use_docker: false`.
- **Backend:** `DockerEnvironmentManager` (`docker_manager.py`) and `RemoteWorkerEnv` (`remote_worker_adapter.py`).
- **Existing Test Coverage:** `test_docker_simulation_workers.py` (uses `TestClient(worker_app)` in-process; does not test `RemoteWorkerEnv` or `docker_manager` over real Docker).
- **Actual Status:** **PARTIALLY COMPLETE / UNVERIFIED** (HTTP contract exists, but containers only run synthetic `NetworkDefenseEnv` math—not real target services/traffic—and frontend never enables `use_docker: true` or queries worker health).

---

## Feature 5: Real-Time Telemetry & WebSocket Streaming

### 5.1 Redis Telemetry Broker & WebSocket Stream
- **Purpose:** Publish 10–20Hz step telemetry and RL metrics over Redis Pub/Sub and stream to the React dashboard via WebSocket.
- **Entry Point:** `broker.publish_event()` (`redis_broker.py`), `WS /ws/v1/experiments/{experiment_id}` (`websocket_handler.py`).
- **Frontend:** `subscribeToTelemetry()` in `frontend/src/services/api.ts`, consumed in `App.tsx`.
- **Backend:** `websocket_handler.py` polls `broker.in_memory_event_buffer` every 50ms. It **never** subscribes to Redis Pub/Sub and **never** filters by `experiment_id`.
- **Existing Test Coverage:** `test_api_endpoints.py::test_websocket_telemetry_connection`, `test_e2e_acceptance.py`.
- **Actual Status:** **PARTIALLY COMPLETE** (in-memory WS streaming works for single-process; Redis Pub/Sub subscriber path is unimplemented/unused).

---

## Feature 6: Gemma 4 AI Reasoning & Explanation (Domain C)

### 6.1 Out-of-Band Incident Analysis & 4-Key Rotation (`GemmaReasoningService`)
- **Purpose:** Analyze incident metrics and enforced policies using Google Gemma 4 / Gemini API with 4-key rotation (`LOCALHOST_KEY1..4`).
- **Entry Point:** `GemmaReasoningService.analyze_incident_and_defense()` (`backend/app/gemma/service.py`), `GET /api/v1/experiments/{id}/report`.
- **Frontend:** `AiReasoningView.tsx`, `TerminalCLI.tsx` (`gemma` command).
- **Backend:** Reads env keys into `self.keys`, builds `prompt_payload`, and **immediately calls `self._synthesize_analysis(prompt_payload)`** in both `try` and `except` blocks. No Gemini/Gemma SDK is installed or called. Furthermore, `routes_metrics.py` passes **hardcoded** metrics (`98.2%`, `T1499..T1046`) to `GemmaReasoningService`.
- **Database Interaction:** None (`GemmaReport` ORM table is never written to).
- **Existing Test Coverage:** `test_gemma_service.py` (tests hardcoded output strings).
- **Actual Status:** **PLACEHOLDER / MOCK**.

---

## Feature 7: Hybrid Database Persistence (PostgreSQL + Neo4j)

### 7.1 PostgreSQL 18-Table Relational Store (`backend/db/models.py`, `postgres.py`, `seed.py`)
- **Purpose:** Persist users, roles, environments, MITRE catalog, simulation runs, telemetry, detections, RL actions, DDPS approvals, Gemma reports, and evaluation results.
- **Backend:** Initializes tables on startup via `init_db()` and seeds via `seed_database()`, with silent fallback to in-memory SQLite.
- **Actual Usage:** Only 7 of 20 ORM models are ever queried or written (`Environment`, `MitreCatalogVersion`, `MitreTechnique`, `MitreMapping`, `AttackScenario`, `SimulationRun`, `EvaluationResult`, plus `User`/`Role`/`UserRole` seeded once). The other 10+ operational tables (`TelemetryMetric`, `SecurityObservation`, `TechniqueDetection`, `TrainingRun`, `RLAction`, `ActionApproval`, `SecurityViolation`, `DefenseAction`, `DefencePolicy`, `GemmaReport`) are **never written to** by any runtime code.
- **Actual Status:** **PARTIALLY COMPLETE** (schema exists, most tables are dead/unused).

### 7.2 Ephemeral Neo4j 5 Graph Lifecycle (`EphemeralGraphManager`)
- **Purpose:** Hydrate run-scoped topology in Neo4j, mark active incidents, mutate `ALLOWS_TRAFFIC_TO` → `DENIES_TRAFFIC_TO`, compute BFS blast radius, snapshot & `DETACH DELETE` on stop.
- **Entry Point:** `POST /api/simulations/start`, `POST /api/simulations/{id}/stop` (`routes_simulations.py`).
- **Backend:** `EphemeralGraphManager` (`backend/db/neo4j_ephemeral.py`) with in-memory BFS fallback.
- **Bugs/Gaps:** `seed.py` seeds `target_service` (`auth_svc`, etc.) that doesn't match `CANONICAL_TOPOLOGY_TEMPLATE` (`auth_service`, etc.), so `record_active_incident` fails to match nodes. `stop_simulation` writes hardcoded `EvaluationResult` numbers. No frontend integration.
- **Existing Test Coverage:** `test_database_neo4j.py` (tests in-memory fallback only unless Neo4j is running locally).
- **Actual Status:** **PARTIALLY COMPLETE / UNVERIFIED** (live Neo4j path unverified; `mutate_traffic_policy` is never called by any API route or training loop).

---

## Feature 8: MITRE ATT&CK STIX 2.1 Catalog & AEGIS Mapping

### 8.1 STIX Importer & Catalog API (`backend/mitre/importer.py`, `routes_mitre.py`)
- **Purpose:** Import STIX 2.1 `Containers` techniques from `enterprise-attack.json`, bind `aegis-mapping.json` priority tiers, and expose `/api/mitre/*` endpoints.
- **Entry Point:** `seed_database()`, `POST /api/mitre/import`, `GET /api/mitre/techniques`, `GET /api/mitre/techniques/{id}`, `GET /api/mitre/coverage`.
- **Frontend:** None (no UI page or API call consumes `/api/mitre/*`).
- **Existing Test Coverage:** `test_database_neo4j.py::test_domain_2_mitre_catalog_and_mappings`, `test_api_endpoints` in `test_database_neo4j.py`.
- **Actual Status:** **COMPLETE** (backend/DB), **NOT IMPLEMENTED** (frontend integration).

---

## Feature 9: Authentication, Authorization & Identity

### 9.1 Users, Roles & RBAC
- **Purpose:** Manage users (`admin`, `operator`, `analyst`, `auditor`), login, sessions/JWTs, and endpoint authorization.
- **Implementation:** `User`, `Role`, `UserRole` tables exist in `backend/db/models.py`, and `seed.py` inserts an `admin` user with literal `password_hash="sha256$hashed_admin_password"`.
- **API/Frontend:** **Zero** login, logout, token, or RBAC middleware/dependencies exist anywhere in `backend/app/` or `frontend/`.
- **Actual Status:** **NOT IMPLEMENTED**.

---

## Feature 10: Web Dashboard & Interactive Terminal CLI (`frontend/`)

### 10.1 Overview & Live Benchmark Views (`MetricsCards`, `InstanceCards`, `AvailabilitySection`, `BenchmarkTable`, `BenchmarkVisualizations`)
- **Purpose:** Display live 4-environment comparison metrics from WebSocket telemetry and experiment report.
- **Actual Status:** **PARTIALLY COMPLETE** (live WS updates work for availability/blast radius/Env-B MTTC & RDI, while Env-C/D MTTC & RDI and initial state are hardcoded).

### 10.2 Policy Stack View (`PolicyStackView.tsx`)
- **Purpose:** Visualize the 8 enforced DDPS control levels.
- **Actual Status:** **COMPLETE** (updates from WS `enforced_policy`; static fallback when idle).

### 10.3 Static/Mock Views (`SimulationsView.tsx`, `CyberRangeView.tsx`, `InstanceDetailModal.tsx`)
- **Purpose:** Display live node topology, Docker container health, and deep per-instance protocol modulation.
- **Actual Status:** **PLACEHOLDER / MOCK** (all node metrics, container health, protocol descriptions, and timelines are hardcoded in TSX).

### 10.4 Interactive Terminal CLI (`TerminalCLI.tsx`)
- **Purpose:** Command-line drawer with history, quick-action chips, `start`/`stop`, `instances`, `inspect`, `protocols`, `topology`, `gemma`, `scenarios`, `clear`.
- **Actual Status:** **PARTIALLY COMPLETE** (`start`/`stop`/`instances`/`inspect`/`gemma` connect to app state/API; `protocols`, `topology`, `scenarios` print hardcoded strings).

### 10.5 Non-Functional UI Controls (`Header.tsx`, `Sidebar.tsx`)
- **Purpose:** Workspace selector, Workspace settings, Policy Focus dropdown.
- **Actual Status:** **PLACEHOLDER / MOCK** (non-interactive `<div>` elements).
