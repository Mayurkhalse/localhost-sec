# Backend API Reference (Verified Against Source)

**Base URL:** `http://localhost:8000` (Swagger UI at `/docs`)

## 1. Health & Root (`backend/app/main.py`)
- `GET /`, `GET /health`, `GET /api/v1/health` — Returns orchestrator status, `trainer_status`, `telemetry_broker` status, and `docker_workers` URLs (`IMPLEMENTED`).
- `GET /dashboard` — Serves `frontend/dist/index.html` or fallback HTML (`IMPLEMENTED`).

## 2. Training Lifecycle (`backend/app/api/routes_training.py`)
- `POST /api/v1/training/start` — Starts `CentralTrainingService` (`IMPLEMENTED`).
- `POST /api/v1/training/{experiment_id}/pause` — Pauses active training (`IMPLEMENTED`).
- `POST /api/v1/training/{experiment_id}/resume` — Resumes paused training (`IMPLEMENTED`).
- `POST /api/v1/training/{experiment_id}/stop` — Stops training cleanly (`IMPLEMENTED`).
- `GET /api/v1/training/{experiment_id}/status` — Returns `TrainingState`, progress, `worker_health`, `last_error` (`IMPLEMENTED`).

## 3. Metrics & Reports (`backend/app/api/routes_metrics.py`)
- `GET /api/v1/metrics/{experiment_id}` — Returns episode logs and `aggregated_metrics` (`IMPLEMENTED`).
- `GET /api/v1/experiments/{experiment_id}/report` — Aggregates real metrics via `MetricsAggregationService`; returns `404` for unknown `experiment_id` (`IMPLEMENTED`).

## 4. Cyber-Range Simulations (`backend/app/api/routes_simulations.py`)
- `POST /api/simulations/start` — Hydrates Neo4j & transitions `CREATED → INITIALIZING → RUNNING` (`IMPLEMENTED`).
- `POST /api/simulations/{run_id}/stop` — Idempotently stops simulation, computes real DB/Neo4j metrics once, purges Neo4j (`IMPLEMENTED`).
- `POST /api/simulations/{run_id}/cancel` — Idempotently cancels simulation and purges Neo4j (`IMPLEMENTED`).
- `GET /api/simulations/{run_id}/results` — Returns run metadata, `evaluation`, and `aggregated_metrics` (`IMPLEMENTED`).
- `GET /api/simulations` — Lists recent `SimulationRun` records (`IMPLEMENTED`).

## 5. Environments, Scenarios, Policy & MITRE
- `GET /api/v1/environments`, `GET /api/v1/environments/{id}`, `POST /api/v1/environments/{id}/reset` (`IMPLEMENTED`).
- `POST /api/v1/environments`, `POST /api/v1/environments/{id}/start`, `POST /api/v1/environments/{id}/stop` (`PARTIALLY IMPLEMENTED` — no-op stubs).
- `GET /api/v1/scenarios` (`IMPLEMENTED`); `POST /api/v1/scenarios` (`PARTIALLY IMPLEMENTED` — no-op stub).
- `GET /api/v1/policy/metadata`, `GET /api/v1/policy/checkpoint`, `GET /api/v1/policy/actions` (`IMPLEMENTED`; `/actions` queries `ActionApproval` which is empty at runtime).
- `GET /api/mitre/techniques`, `GET /api/mitre/techniques/{id}`, `GET /api/mitre/coverage`, `POST /api/mitre/import` (`IMPLEMENTED`).

## 6. WebSocket (`backend/app/api/websocket_handler.py`)
- `WS /ws/v1/experiments/{experiment_id}` — Sends `websocket.connected` handshake, then streams from per-client bounded `asyncio.Queue` (`IMPLEMENTED`).

## 7. Worker Server (`backend/app/worker_server.py`, Ports `8001`–`8004`)
- `GET /health`, `POST /reset`, `POST /step`, `GET /observation`, `GET /status` (`IMPLEMENTED`).
