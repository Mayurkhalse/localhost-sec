# Backend Architecture (`backend/`)

**Status:** `IMPLEMENTED` (Core orchestrator, Sprint 01 reliability & metrics services; some route stubs remain)

## Documentation
- [API_REFERENCE.md](API_REFERENCE.md) — Verified inventory of all REST and WebSocket endpoints.
- [backend-component-architecture.mmd](../01-architecture/diagrams/backend-component-architecture.mmd)
- [event-flow.mmd](../01-architecture/diagrams/event-flow.mmd)

## Key Modules
- **Entrypoint:** `backend/app/main.py` (mounts 8 routers, `frontend/dist/`, and manages async Redis Pub/Sub lifespan).
- **Orchestrator Services (`backend/app/orchestrator/`):**
  - `training_service.py`: `CentralTrainingService` (`TrainingState` machine, bounded retries, `try/finally` cleanup).
  - `metrics_service.py`: `MetricsAggregationService` (real episode & DB aggregation, no fabricated metrics).
  - `simulation_lifecycle.py`: `SimulationLifecycleManager` (validated state transitions, per-run `asyncio.Lock`, idempotent stop/cancel, Neo4j teardown).
- **Telemetry:** `backend/app/telemetry/redis_broker.py` + `backend/app/api/websocket_handler.py`.
