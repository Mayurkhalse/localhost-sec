# 04 — End-to-End Workflow and Integration Audit

This audit traces the primary end-to-end workflows across **Frontend → API → Service → Simulation/RL/DDPS → Database/Broker → Response → Frontend** to identify broken boundaries, incompatible schemas, and disconnected components.

---

## Workflow 1: Dashboard Simulation Run (Start → Live Telemetry → Stop → Report)

**Intended Path:**  
`Header.tsx / TerminalCLI.tsx` → `App.tsx::handleRunSimulation()` → `POST /api/v1/training/start` → `CentralTrainingService` → `ParallelEnvironmentManager` / `RemoteWorkerEnv` → `PPOAgent` + `DynamicDefensivePolicyStack` → `RedisTelemetryBroker` → `WS /ws/v1/experiments/exp-live` → `App.tsx` → `GET /api/v1/experiments/exp-live/report` → `AiReasoningView.tsx`.

### Findings:
1. **Connected & Functional (In-Process Mode):**
   - `App.tsx` calls `POST /api/v1/training/start` (`use_docker: false`, `max_episodes: 2`, `steps_per_episode: 50`).
   - `CentralTrainingService._training_loop` steps `ParallelEnvironmentManager`, runs `PPOAgent.select_action`, updates `PPOAgent` at episode end, saves `m1_ppo_policy.pt`, and publishes `environment.telemetry` events to `broker.in_memory_event_buffer`.
   - `websocket_handler.py` polls `in_memory_event_buffer` every 50ms and pushes JSON frames to `App.tsx`, updating `MetricsCards`, `InstanceCards`, `AvailabilitySection`, `BenchmarkTable`, `BenchmarkVisualizations`, and `PolicyStackView`.
2. **Broken Integration Boundaries:**
   - **Hardcoded Report Override (`routes_metrics.py:25-55`):** When `experiment.completed` arrives, `App.tsx` calls `fetchExperimentReport('exp-live')`. `get_experiment_report()` ignores `trainer_service.get_metrics()` for `benchmark_summary`, returning hardcoded constants (`39.8%`, `98.2%`, `96.5%`, `74.8%`) and calling `GemmaReasoningService` with hardcoded metrics (`98.2%`, `T1499..T1046`).
   - **No Real Gemma Call (`gemma/service.py:82-88`):** `GemmaReasoningService` never calls Gemini/Gemma APIs; it returns static template strings.
   - **Docker Mode Unreachable from UI (`App.tsx:136`):** `use_docker: false` is hardcoded in `App.tsx`, so the React UI never exercises `RemoteWorkerEnv` or `docker-compose.yml` workers.
   - **Redis Pub/Sub Disconnected (`websocket_handler.py:58-80`):** Even when Redis is running and `broker.publish_event()` publishes to Redis, the WebSocket handler only reads `broker.in_memory_event_buffer`.
   - **Zero Database Persistence:** None of the training runs, RL actions, DDPS approvals, telemetry metrics, or Gemma reports are persisted to PostgreSQL (`TrainingRun`, `RLAction`, `ActionApproval`, `TelemetryMetric`, `GemmaReport` remain empty).

---

## Workflow 2: Cyber-Range Simulation & Ephemeral Neo4j Graph Lifecycle

**Intended Path:**  
Client → `POST /api/simulations/start` → PostgreSQL (`SimulationRun`) + Neo4j (`hydrate_environment`, `record_active_incident`) → Simulation execution → `POST /api/simulations/{run_id}/stop` → Neo4j (`compute_blast_radius`, `snapshot_and_teardown`) → PostgreSQL (`EvaluationResult`) → `GET /api/simulations/{run_id}/results`.

### Findings:
1. **Disconnected from UI:** No frontend component or `api.ts` function calls `/api/simulations/*`.
2. **Broken Node ID Contract (`seed.py` vs `network_graph.py`):**
   - `seed.py` seeds `Environment.baseline_topology_template` using `NetworkTopology` node IDs (`auth_service`, `edge_gateway`, `ci_runner`, `application_service`, `app_gateway`).
   - `seed.py` seeds `AttackScenario.target_service` with **abbreviated IDs** (`auth_svc`, `edge_gw`, `runner`, `app_svc`, `app_gw`).
   - In `routes_simulations.py:82-89`, `record_active_incident(..., target_node=scen.target_service)` runs `MATCH (target:ContainerNode {..., node_id: $target_node})`, which **matches 0 nodes** in Neo4j!
3. **No Simulation Execution Between Start and Stop:** `start_simulation` only writes a DB row and hydrates Neo4j. Nothing steps a simulation or mutates graph edges (`mutate_traffic_policy` is never called).
4. **Hardcoded Evaluation Results (`routes_simulations.py:139-154`):** `stop_simulation` fabricates `EvaluationResult` (`detection_time_ms=145.0`, `mitigation_time_ms=280.0`, `legitimate_success_rate=0.9850` or `0.4500`, `latency_p50_ms=4.50`, etc.) instead of measuring anything.

---

## Workflow 3: DDPS Validation & Policy Enforcement

**Intended Path:**  
`PPOAgent` → `DefensiveActionProposal` → `DynamicDefensivePolicyStack` (5 stages + $\Omega_1$–$\Omega_5$) → `NetworkDefenseEnv` enforcement + DB audit (`ActionApproval`, `SecurityViolation`).

### Findings:
1. **Invariant Bypass Check Never Triggered (`network_defense_env.py:137-140`):** `NetworkDefenseEnv.step()` calls `self.ddps.validate_and_enforce(proposed_action=proposal, current_step=self.current_step)` without passing `attempted_illegal_bypass`. Thus `OMEGA_1` is never triggered during actual simulations—only in unit tests that manually pass `attempted_illegal_bypass=True`.
2. **4 of 8 Action Heads Are No-Ops (`network_defense_env.py:152-228`):** `connection_limit_level`, `app_quota_level`, `app_concurrency_level`, and `egress_limit_level` do not affect any node state or request drop math; they only increase `defensive_overhead`.
3. **Mismatched Action Names (`routes_policy.py` vs `schemas/models.py`):** `GET /api/v1/policy/metadata` returns 8 action names (`edge_rate_limit`, ..., `rollback_trigger`) that differ from `DefensiveActionProposal` fields (`edge_rate_limit_level`, ..., `workload_priority_level`), requiring an alias dict in `DefensiveActionProposal.__init__`.
4. **Empty Action History (`routes_policy.py:67-99`):** `GET /api/v1/policy/actions` queries PostgreSQL `ActionApproval`, which is never written by `DynamicDefensivePolicyStack`.

---

## Workflow 4: Docker Worker & Environment Management

**Intended Path:**  
`App.tsx` / `CyberRangeView.tsx` → `/api/v1/environments` & `docker_manager` → `worker-a..d` (`worker_server.py`).

### Findings:
1. **Frontend Completely Disconnected:** `CyberRangeView.tsx` renders a hardcoded static list of 5 containers (`healthy: true`). `fetchEnvironments()` in `api.ts` is dead code.
2. **Stubbed Control Endpoints (`routes_environments.py:56-103`):** `POST /api/v1/environments`, `POST /{id}/start`, `POST /{id}/stop` do not call `docker_manager.start_all()` or `stop_all()`—they just return `{"status": "started"}` / `{"status": "stopped"}`.
3. **Environment ID Mismatch:** PostgreSQL `environments` table uses `ENV-A`..`ENV-D`, whereas `docker_manager.py`, `routes_environments.py`, and `vector_manager.py` use `env_a_baseline`..`env_d_experimental`.

---

## Workflow 5: MITRE ATT&CK Catalog

**Intended Path:**  
`enterprise-attack.json` + `aegis-mapping.json` → `importer.py` → PostgreSQL (`MitreTechnique`, `MitreMapping`) → `/api/mitre/*` → Frontend / ScenarioEngine.

### Findings:
- Backend pipeline (`importer.py` → DB → `routes_mitre.py`) is connected and coherent.
- **Boundary Gap:** Neither the React frontend nor `ScenarioEngine` (`incident_engine.py`) consumes `/api/mitre/*` or `MitreTechnique`/`MitreMapping`.
