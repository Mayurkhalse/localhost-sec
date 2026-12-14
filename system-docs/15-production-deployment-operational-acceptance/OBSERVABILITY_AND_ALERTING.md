# Production Observability & Alerting

## Health & Metrics Endpoints

- `GET /api/v1/health/live`: Process liveness + `instance_id` (unaffected by optional AI provider outages).
- `GET /api/v1/health/ready`: Returns `200` when PostgreSQL is healthy (`redis: ok | degraded`), `503` when PostgreSQL is unavailable.
- `GET /api/v1/health/detailed`: Authenticated (`incidents:view`) status for DB pool, Redis, Neo4j, Docker, workers, and AI provider.
- `GET /api/v1/distributed/metrics`: Authenticated (`incidents:view`) metrics for `instance_id`, Redis latency/cache/rate-limits, WebSocket broker, PostgreSQL pool & slow-query stats, `job_queue`, and `outbox_backlog`.

## Alert Specification (Documented Thresholds — External Alertmanager Not Configured)

| Alert Condition | Metric / Signal | Threshold | Severity |
| :--- | :--- | :--- | :--- |
| Readiness Failure | `/api/v1/health/ready` != `200` | > 30s | Critical |
| Dead-Letter Growth | `job_queue.dead_letter` | > 0 new rows | High |
| Outbox Backlog | `outbox_backlog.pending + failed` | > 100 for 5m | High |
| DB Slow Queries | `postgres_pool.query_stats.slow_queries` | > 10/min | Medium |
| Redis Outage | `redis.connected == false` | > 60s | High |
| AI Provider Outage | `ai_provider.operating_state != ONLINE` | > 5m | Medium |
