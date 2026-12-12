# Current System Architecture — BastionX (`localhost-sec`)

**Document Status:** Canonical (Verified against source code as of Sprint 02.1)  
**Scope:** Actual runtime architecture, boundaries, dependencies, and verified gaps.

---

## 1. System Overview

BastionX is a Python/FastAPI + React/TypeScript cyber-defence experimentation platform. At runtime, a FastAPI orchestrator (`backend/app/main.py`) serves both the REST/WebSocket API and the pre-built React SPA (`frontend/dist/`). It coordinates a background PPO training loop (`CentralTrainingService`) across 4 parallel simulation environments—either in-process (`ParallelEnvironmentManager`) or over HTTP (`RemoteWorkerEnv` → Docker `worker_server.py`)—and streams telemetry over Redis Pub/Sub + per-client `asyncio.Queue`s to the dashboard.

---

## 2. Architectural Style

- **Modular Monolith Orchestrator** (`backend/app/main.py`) with an **Event-Driven Pub/Sub Telemetry Bus** (`RedisTelemetryBroker`) and **Optional Distributed HTTP Simulation Workers** (`worker_server.py`).
- **Dual-Track Reality:** The codebase currently contains two loosely coupled tracks:
  1. **Live RL / WebSocket Track:** `CentralTrainingService` → `NetworkDefenseEnv` / `RemoteWorkerEnv` → `PPOAgent` + `DDPS` → `RedisTelemetryBroker` → `WS /ws/v1/experiments/{id}` → React Overview.
  2. **AEGIS / Hybrid DB Track:** `PostgreSQL` (20 ORM models) + `EphemeralGraphManager` (Neo4j 5) + `MITRE Importer` → `/api/mitre/*` & `/api/simulations/*`.

---

## 3. Major System Boundaries

| Boundary | Transport / Protocol | Status | Notes |
|---|---|---|---|
| Browser ↔ FastAPI / `server.js` | HTTP/REST & WebSocket (`/api/*`, `/ws/v1/*`) | `IMPLEMENTED` | No authentication/RBAC enforced; CORS is `allow_origins=["*"]`. |
| Orchestrator ↔ Redis 7 | TCP (`REDIS_HOST:REDIS_PORT`, default `localhost:6380`) | `IMPLEMENTED` | Async Pub/Sub subscriber + sync publisher; degrades explicitly to local `asyncio.Queue` fan-out if Redis is offline. |
| Orchestrator ↔ Docker Workers | HTTP/REST (`http://localhost:8001..8004`) | `PARTIALLY IMPLEMENTED` | Works via `RemoteWorkerEnv` when `use_docker=true`, but React UI hardcodes `use_docker: false`. |
| Orchestrator ↔ PostgreSQL 16 | SQLAlchemy (`localhost:5433/localhost_db`) | `PARTIALLY IMPLEMENTED` | Falls back silently to `sqlite:///:memory:` if Postgres is unreachable. |
| Orchestrator ↔ Neo4j 5 | Bolt (`bolt://localhost:7687`, or `7688` locally) | `PARTIALLY IMPLEMENTED` | Falls back silently to an in-memory dict + BFS graph if Neo4j is unreachable. |
| Orchestrator ↔ Cyber-Range Containers | Docker CLI (`--internal` bridge, non-privileged) | `IMPLEMENTED` | Per-run `CyberRangeOrchestrator` with resource limits, health checks & cleanup |
| Orchestrator ↔ Gemini/Gemma API | HTTPS (`GemmaProvider`: Gemini / Ollama / OpenAI-compat) | `IMPLEMENTED` *(Offline fallback when credentials unset)* | Bounded retries/timeouts, secret redaction, evidence grounding & injection fencing. |

---

## 4. Component Inventory & Status

| Component | Responsibility | Actual Source Location | Dependencies | Status |
|---|---|---|---|---|
| **FastAPI App & Lifespan** | Router mounting, static SPA serving, DB init/seed, async Redis lifecycle | `backend/app/main.py` | `api/*`, `broker`, `db/*` | `IMPLEMENTED` |
| **NetworkDefenseEnv** | 14-dim obs, 8-action Gymnasium env, `T1499`/`T1110`/`T1059`/`T1046`/`T1190`/`T1048` dynamics | `backend/app/environments/network_defense_env.py` | `NetworkTopology`, `ScenarioEngine`, `DDPS` | `IMPLEMENTED` (all 8 action heads & held-out `T1190`/`T1048` active) |
| **ParallelEnvironmentManager** | Synchronous 4-env wrapper (`env_a_baseline`, `env_b_adaptive`, `env_c_hardened`, `env_d_experimental` on held-out/alt scenario) | `backend/app/environments/vector_manager.py` | `NetworkDefenseEnv` | `IMPLEMENTED` |
| **PPOAgent & ActorCritic** | Shared PyTorch `14→64→64→8×3` Actor-Critic with GAE, clipped loss, input validation & seeding | `backend/app/rl/ppo_agent.py` | `torch`, `numpy` | `IMPLEMENTED` (`update()`, checkpointing & seeding verified; short 4-ep horizons remain unstable) |
| **DDPS Pipeline** | 5-stage validation, $\Omega_1$–$\Omega_5$, cooldown/hysteresis, `> 0.80` auto-rollback with input validation | `backend/app/ddps/policy_stack.py` | `schemas/models.py`, `broker` | `IMPLEMENTED` ($\Omega_1$–$\Omega_5$ & rollback verified) |
| **CentralTrainingService** | Threaded PPO loop, `TrainingState` machine, bounded worker retries, cleanup | `backend/app/orchestrator/training_service.py` | `ParallelEnvironmentManager`, `RemoteWorkerEnv`, `PPOAgent`, `persistence_service`, `broker` | `IMPLEMENTED` |
| **RuntimePersistenceService** | Atomic per-episode persistence (`SimulationRun`, `RLAction`, `ActionApproval`, `SecurityViolation`, `EvaluationResult`) | `backend/app/orchestrator/persistence_service.py` | `backend/db/models.py`, `migrations.py`, `SessionLocal` | `IMPLEMENTED` (verified on PostgreSQL 16 after migration `001`) |
| **MetricsAggregationService** | Real episode & DB metric aggregation (no fabricated values) | `backend/app/orchestrator/metrics_service.py` | `backend/db/models.py` | `IMPLEMENTED` |
| **SimulationLifecycleManager** | Validated simulation states, locking, idempotent stop/cancel, Neo4j teardown | `backend/app/orchestrator/simulation_lifecycle.py` | `ephemeral_neo4j`, `metrics_aggregator`, `broker` | `IMPLEMENTED` |
| **RedisTelemetryBroker** | Redis Pub/Sub + per-client bounded `asyncio.Queue` (`drop_oldest` overflow) | `backend/app/telemetry/redis_broker.py` | `redis`, `redis.asyncio` | `IMPLEMENTED` |
| **WebSocket Handler** | Streams per-client queue frames to `/ws/v1/experiments/{id}` | `backend/app/api/websocket_handler.py` | `broker`, `ConnectionManager` | `IMPLEMENTED` |
| **Worker Server & Adapter** | Containerized FastAPI wrapper around `NetworkDefenseEnv` + `RemoteWorkerEnv` | `backend/app/worker_server.py`, `remote_worker_adapter.py`, `docker_manager.py` | `FastAPI`, `httpx`, `docker compose` | `PARTIALLY IMPLEMENTED` (synthetic math only) |
| **AISecurityService (Domain C)** | Scoped context, prompt-injection defense, Gemma provider, evidence validator, DDPS-gated recommendations, PostgreSQL audit & fallback | `backend/app/ai_security/*`, `api/routes_ai.py` | `GemmaProvider`, `DefenseStateMachine`, `SQLAlchemy` | `IMPLEMENTED` *(Live external inference gated by provider key)* |
| **MITRE STIX Importer** | Parses `enterprise-attack.json` + `aegis-mapping.json` into Postgres | `backend/mitre/importer.py`, `backend/app/api/routes_mitre.py` | `SQLAlchemy` | `IMPLEMENTED` (no frontend consumer) |
| **PostgreSQL ORM, Migrations & Seeder** | 20 ORM models across 5 domains, `migrations.py` (`001_nullable_evaluation_metrics`), initial seed | `backend/db/models.py`, `postgres.py`, `migrations.py`, `seed.py` | `sqlalchemy`, `psycopg2` | `IMPLEMENTED` (Domain A runtime tables verified on PostgreSQL 16; 8 AEGIS/domain tables unused) |
| **EphemeralGraphManager** | Run-scoped Neo4j hydration, BFS blast radius, `DETACH DELETE` teardown | `backend/db/neo4j_ephemeral.py` | `neo4j` | `PARTIALLY IMPLEMENTED` (`seed.py` node ID mismatch) |
| **React Dashboard SPA** | 7-tab command deck + docked `TerminalCLI` | `frontend/src/App.tsx`, `frontend/src/components/*` | `React 18`, `Vite`, `Tailwind` | `PARTIALLY IMPLEMENTED` (Overview/PolicyStack live; sub-views static) |
| **CyberRangeOrchestrator** | Per-run isolated Docker network, container health, resource limits, compensating cleanup | `backend/app/cyber_range/orchestrator.py`, `api/routes_cyber_range.py` | `docker`, `SQLAlchemy`, `broker` | `IMPLEMENTED` |
| **AEGIS Detection, Correlation & Defense** | Telemetry ingestion (`T1110`/`T1190`/`T1048`), incident correlation, `DefenseStateMachine`, Human Approval API | `backend/app/aegis/*`, `api/routes_aegis.py`, `api/routes_approvals.py` | `DDPS`, `SQLAlchemy`, `broker` | `IMPLEMENTED` (DDPS $\Omega_1$–$\Omega_5$ enforced before approval/execution) |
| **Auth / RBAC** | PBKDF2-SHA256 hashing, HS256 JWTs, deny-by-default roles (`ADMIN`, `SECURITY_OPERATOR`, `ANALYST`, `VIEWER`) | `backend/app/auth/security.py`, `api/routes_auth.py` | `SQLAlchemy` (`User`, `Role`, `UserRole`) | `IMPLEMENTED` (protected cyber-range, AEGIS & approval routes) |

---

## 5. Domain A, B, C & AEGIS Architectures

- **Domain A:** Runs synchronously in-process (`ParallelEnvironmentManager`) or over HTTP (`RemoteWorkerEnv`). `PPOAgent` samples 8 discrete actions `[0,1,2]^8`, `DDPS` validates cooldown/bounds, and `NetworkDefenseEnv` updates the 8-node `NetworkTopology` health scores.
- **Domain B:** `docker-compose.yml` defines `postgres`, `neo4j`, `redis`, and `worker-a..d` on `localhost-net`. Workers expose `/health`, `/reset`, `/step`, `/observation`, `/status` wrapping `NetworkDefenseEnv`. Real target microservices (Nginx/Envoy, JWT auth, Locust) are `PLANNED`.
- **Domain C:** `GemmaReasoningService` is invoked by `routes_metrics.py` (`GET /api/v1/experiments/{id}/report`) and `run_m1_demo.py`. It currently synthesizes deterministic text without external API calls.
- **AEGIS:** Only the STIX 2.1 catalog importer (`backend/mitre/`) and `SimulationRun`/`EvaluationResult` persistence exist; `DefenseStateMachine`, `DetectionEngine`, `CorrelationEngine`, and `DefenseModule` plugins are `NOT IMPLEMENTED`.

---

## 6. Backend & Frontend Architectures

- **Backend:** FastAPI app with 8 routers (`environments`, `scenarios`, `training`, `metrics`, `websocket`, `mitre`, `simulations`, `policy`). `routes_environments.py` (`POST /create`, `/start`, `/stop`) and `routes_scenarios.py` (`POST`) remain no-op stubs.
- **Frontend:** Single-page React app (`App.tsx`) subscribing to `/ws/v1/experiments/exp-live` and fetching `/api/v1/experiments/exp-live/report`. `Overview` and `PolicyStackView` update from live WebSocket frames; `SimulationsView`, `CyberRangeView`, and `InstanceDetailModal` render static mock data.

---

## 7. Data, Telemetry & Lifecycle Architectures

- **Telemetry & WebSockets:** `CentralTrainingService` → `broker.publish_event()` → Redis Pub/Sub (or local fallback) → `_redis_subscriber_loop()` → per-client `asyncio.Queue(maxsize=WS_CLIENT_QUEUE_SIZE)` → `websocket_experiment_telemetry`.
- **Training Lifecycle:** `IDLE → STARTING → RUNNING ↔ PAUSED → STOPPING → COMPLETED | FAILED | IDLE (cancelled)` with guaranteed `finally` cleanup.
- **Simulation Lifecycle:** `CREATED → INITIALIZING → RUNNING → PAUSED → STOPPING → COMPLETED | FAILED | CANCELLED` persisted in `SimulationRun.status` and guarded by per-run `asyncio.Lock`.

---

## 8. Security, Deployment & CI/CD

- **Security Boundaries:** Currently unauthenticated local-operator tool; `torch.load` in `ppo_agent.py` lacks `weights_only=True`; CORS is `*`.
- **Deployment:** Local `.venv` (`python -m backend.app.main` serving `frontend/dist/` on `:8000`) + optional `docker compose up -d` (7 containers). `Dockerfile` uses CPU-only PyTorch wheels.
- **Testing & CI:** `.github/workflows/ci.yml` runs `backend` (Ruff, Mypy, 43 Pytest tests with 84.45% coverage), `frontend` (ESLint, `tsc --noEmit`, 7 Vitest tests, `vite build`), `integration` (Postgres + Redis containers), and `security` (`bandit`, `pip-audit`, `npm audit`).

---

## 9. Known Architectural Gaps & Planned Evolution

1. **PPO Horizon Sensitivity:** 4-episode training has high variance and can hit the step-60 $\Omega_3$ `segmentation_mode=0` trap; 12+ seeded episodes mitigate this but long-horizon convergence remains an active tuning area.
2. **ID Mismatches:** `seed.py` (`ENV-A..D`, `auth_svc`) vs. `vector_manager.py` (`env_a_baseline..`) & `NetworkTopology` (`auth_service`).
3. **Unused ORM Tables:** 8 of 20 ORM tables (`TelemetryMetric`, `SecurityObservation`, `TechniqueDetection`, `DefenseAction`, `DefencePolicy`, `GemmaReport`, `TrainingRun`, `UserRole`) remain unused at runtime.
4. **Static Frontend Sub-Views:** `SimulationsView`, `CyberRangeView`, and `InstanceDetailModal` still render static mock data.
5. **Unimplemented Components (Sprint 03+):** Real Gemini/Gemma API integration (Domain C), real containerized target services (Domain B), AEGIS detection/correlation/plugin engine, and Auth/RBAC.
