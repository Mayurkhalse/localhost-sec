# Distributed Observability

## Implemented Telemetry (`backend/app/api/routes_distributed.py`, `backend/app/main.py`)

- **Instance & Worker Identity:** `BASTIONX_INSTANCE_ID` (returned in `X-Instance-ID` response header, `/api/v1/health/live`, `/api/v1/health/ready`, `/api/v1/distributed/metrics`, and structured JSON logs) and `BASTIONX_WORKER_ID`.
- **Metrics Endpoint (`GET /api/v1/distributed/metrics`, RBAC `incidents:view`):**
  - `redis`: `connected`, `degraded_mode`, `latency_ms`, `pool_max_connections`, `cache_hits`, `cache_misses`, `rate_limit_blocked`, `lock_failures`.
  - `websocket_broker`: `redis_connected`, `degraded_mode`, `active_subscribers`, `published_events`, `malformed_events`, `duplicate_events`.
  - `postgres_pool`: `dialect`, `configured_pool_size`, `configured_max_overflow`, `statement_timeout_ms`, `query_stats` (`total_queries`, `slow_queries`, `max_query_ms`), live pool counts.
  - `job_queue`: `pending`, `running`, `retry_wait`, `dead_letter`, `completed`.
  - `outbox_backlog`: `pending`, `failed`, `dispatched`.
- **Readiness Distinction:** `/api/v1/health/ready` returns `200` with `redis: "degraded"` when PostgreSQL is healthy and Redis is offline (non-fatal degraded mode), and `503` when PostgreSQL is unavailable.
