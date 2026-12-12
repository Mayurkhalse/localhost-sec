# Current System Architecture — BastionX (`localhost-sec`)

**Document Status:** Canonical (Updated for Sprint 02)  
**Scope:** Actual implemented system, boundaries, Domain A RL/DDPS enforcement, persistence, and planned extensions.

---

## 1. Project Overview & System Boundaries

BastionX (`localhost-sec`) is a FastAPI + PyTorch + React cyber-defence experimentation platform. The host orchestrator (`backend/app/main.py` on `:8000`) serves the React SPA (`frontend/dist/`), runs the 4-way Domain A RL simulation loop (`CentralTrainingService`), aggregates real metrics (`MetricsAggregationService`), manages simulation lifecycles (`SimulationLifecycleManager`), and streams live telemetry via Redis Pub/Sub and per-client `asyncio.Queue`s.

| Boundary | Transport | Status |
|---|---|---|
| Browser ↔ FastAPI / `server.js` | HTTP/REST & WebSocket (`/api/*`, `/ws/v1/*`) | `IMPLEMENTED` |
| Orchestrator ↔ Redis 7 | TCP Pub/Sub (`REDIS_HOST:REDIS_PORT`) | `IMPLEMENTED` (with explicit local degraded mode) |
| Orchestrator ↔ PostgreSQL 16 | SQLAlchemy (`localhost:5433/localhost_db`) | `IMPLEMENTED` (with SQLite `:memory:` fallback) |
| Orchestrator ↔ Neo4j 5 | Bolt (`bolt://localhost:7687` / `7688`) | `PARTIALLY IMPLEMENTED` (in-memory BFS fallback; `seed.py` node ID mismatch) |
| Orchestrator ↔ Docker Workers | HTTP (`worker-a..d` on `:8001`–`:8004`) | `PARTIALLY IMPLEMENTED` (wraps `NetworkDefenseEnv` math; UI hardcodes `use_docker: false`) |
| Orchestrator ↔ Gemini/Gemma API | Planned HTTPS | `PLANNED` (`GemmaReasoningService` uses deterministic rule templates) |

---

## 2. Major Architectural Domains

| Domain | Status | Summary |
|---|---|---|
| **Domain A: Fast Simulation, PPO & DDPS** | `IMPLEMENTED` | All 8 RL action heads active; `black_sky` (`T1499`, `T1110`, `T1059`, `T1046`) and `held_out_evaluation` (`T1190`, `T1048`) implemented; DDPS invariants $\Omega_1$–$\Omega_5$ and automatic rollback (`error_rate > 0.80`) enforced; real `PPOAgent` training/eval + runtime DB persistence. |
| **Domain B: Docker Cyber-Range** | `PARTIALLY IMPLEMENTED` | `worker_server.py` containers run synthetic `NetworkDefenseEnv` over HTTP; real target microservices (Nginx, JWT auth, Locust) are `PLANNED`. |
| **Domain C: AI Reasoning (Gemma 4)** | `PLANNED` (Rule Mock) | `GemmaReasoningService` returns deterministic structured templates; external LLM calls are `PLANNED`. |
| **AEGIS Detection & Plugins** | `PARTIALLY IMPLEMENTED` | MITRE STIX importer + `/api/mitre/*` `IMPLEMENTED`; `DetectionEngine`, `CorrelationEngine`, `DefenseStateMachine`, and `DefenseModule` plugins are `PLANNED`. |

---

## 3. Component Inventory

| Component | Responsibility | Actual Source | Dependencies | Inputs / Outputs | Endpoints / DB | Status |
|---|---|---|---|---|---|---|
| **NetworkDefenseEnv** | 14-dim obs, 8-action Gymnasium env, `T1499`/`T1110`/`T1059`/`T1046`/`T1190`/`T1048` dynamics | `backend/app/environments/network_defense_env.py` | `NetworkTopology`, `ScenarioEngine`, `DDPS` | Action `[0..2]^8` → `(obs, reward, done, info)` | `worker_server.py` | `IMPLEMENTED` |
| **ParallelEnvironmentManager** | Synchronous 4-env runner (`A`..`D`) | `backend/app/environments/vector_manager.py` | `NetworkDefenseEnv` | `actions_dict` → `obs/reward/done/info` dicts | `training_service.py` | `IMPLEMENTED` |
| **DynamicDefensivePolicyStack** | 5-stage pipeline, $\Omega_1$–$\Omega_5$, hysteresis, >80% auto-rollback | `backend/app/ddps/policy_stack.py` | `DefensiveActionProposal`, `broker` | `proposal + state` → `DDPSValidationResult`, `RollbackResult` | `/api/v1/policy/*`, `ddps.events` | `IMPLEMENTED` |
| **PPOAgent** | Shared `14→64→64→8×3` Actor-Critic with GAE & clipped loss | `backend/app/rl/ppo_agent.py` | `torch`, `numpy` | `obs` → `action`, rollout → loss stats | `models/checkpoints/*.pt` | `IMPLEMENTED` |
| **CentralTrainingService** | Background PPO loop, `TrainingState` machine, bounded retries, cleanup | `backend/app/orchestrator/training_service.py` | `ParallelEnvironmentManager`, `RemoteWorkerEnv`, `PPOAgent`, `persistence_service`, `broker` | Start/Pause/Resume/Stop → telemetry + checkpoints | `/api/v1/training/*` | `IMPLEMENTED` |
| **RuntimePersistenceService** | Persists `SimulationRun`, `RLAction`, `ActionApproval`, `SecurityViolation`, `EvaluationResult` | `backend/app/orchestrator/persistence_service.py` | `backend/db/models.py`, `SessionLocal` | Episode step records + metrics → DB rows | PostgreSQL / SQLite | `IMPLEMENTED` |
| **MetricsAggregationService** | Computes real episode & DB metrics (returns `None` when absent) | `backend/app/orchestrator/metrics_service.py` | `backend/db/models.py` | Episodes / `run_id` → aggregated stats | `/api/v1/metrics/*`, `/report` | `IMPLEMENTED` |
| **SimulationLifecycleManager** | Validated simulation state machine, locking, idempotent stop, Neo4j teardown | `backend/app/orchestrator/simulation_lifecycle.py` | `ephemeral_neo4j`, `metrics_aggregator`, `broker` | Start/Stop/Cancel → `SimulationRun` + `EvaluationResult` | `/api/simulations/*` | `IMPLEMENTED` |
| **RedisTelemetryBroker & WS** | Async Redis Pub/Sub + per-client bounded `asyncio.Queue` (`drop_oldest`) | `backend/app/telemetry/redis_broker.py`, `backend/app/api/websocket_handler.py` | `redis`, `redis.asyncio` | `publish_event()` → WebSocket JSON frames | `/ws/v1/experiments/{id}` | `IMPLEMENTED` |
| **Frontend Dashboard** | React 18 SPA + docked `TerminalCLI` | `frontend/src/App.tsx`, `frontend/src/components/*` | `React 18`, `Vite`, `Tailwind` | WS + REST → live Overview/PolicyStack (mock sub-views) | `/`, `/dashboard` | `PARTIALLY IMPLEMENTED` |
| **GemmaReasoningService** | Incident explanation synthesizer | `backend/app/gemma/service.py` | `pydantic` | Metrics + policy → `GemmaAnalysisReport` | `/api/v1/experiments/{id}/report` | `PARTIALLY IMPLEMENTED` (Mock) |
| **Auth / RBAC** | User login, JWT/sessions, role enforcement | *(Only `User`/`Role` ORM tables)* | — | — | — | `NOT IMPLEMENTED` |

---

## 4. Known Limitations & Deferred Work
- `SimulationsView`, `CyberRangeView`, and `InstanceDetailModal` in `frontend/src/components/` still render static mock data.
- `seed.py` uses `ENV-A..D` / `auth_svc` vs. `vector_manager.py` (`env_a_baseline..`) / `NetworkTopology` (`auth_service`).
- Domain B real containerized microservices, Domain C live Gemini/Gemma API integration, AEGIS detection/plugin engine, and Auth/RBAC are deferred to Sprint 03+.

**Diagrams:** See [system-docs/architecture/README.md](architecture/README.md) and [system-docs/01-architecture/diagrams/README.md](01-architecture/diagrams/README.md).
