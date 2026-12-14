# Sprint 10 — Observability & Alerting Report

## 1. Structured Logs & Correlation IDs (`backend/app/main.py`)
- `correlation_id_middleware` propagates `X-Correlation-ID` across requests and emits structured JSON logs (`event`, `correlation_id`, `method`, `path`, `status`, `latency_ms`) without logging credentials, tokens, or request bodies.

## 2. Health & Operational Metrics Endpoints
- `GET /api/v1/health/live`: Liveness probe.
- `GET /api/v1/health/ready`: PostgreSQL `SELECT 1` + Redis readiness (`200` / `503`).
- `GET /api/v1/health/detailed` (authenticated `incidents:view`): Reports PostgreSQL + connection pool stats (`get_pool_stats()`), Redis, Neo4j (`fallback_ready: true`), Docker, background workers (`trainer` + `docker_workers`), AI provider, and active WebSocket count.
- `GET /api/v1/observability/metrics` (authenticated `incidents:view`): Reports `requests_total`, `errors_4xx`, `errors_5xx`, `latency_ms` (`p50`, `p95`, `p99`), `database_pool`, `websocket_connections`, and `trainer` state.

## 3. Recommended Alert Conditions
1. `health/ready` returns `503` for > 30s (PostgreSQL unreachable).
2. `errors_5xx / requests_total > 2%` over 5m.
3. `database_pool.checkedout >= 25` (approaching `pool_size + max_overflow = 30`).
4. `ai_provider.operating_state == "CIRCUIT_OPEN"` for > 2m.
5. `neo4j.connected == false` (PostgreSQL fallback active; investigate Neo4j).
