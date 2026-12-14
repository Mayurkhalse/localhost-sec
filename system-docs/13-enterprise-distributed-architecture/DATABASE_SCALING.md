# PostgreSQL Scaling & Connection Budget

## Pool Configuration (`backend/db/postgres.py`)

- Configurable per-process pool parameters: `POSTGRES_POOL_SIZE` (default `10`), `POSTGRES_MAX_OVERFLOW` (default `10`), `POSTGRES_POOL_TIMEOUT` (`15s`), `POSTGRES_POOL_RECYCLE` (`1800s`), `POSTGRES_STATEMENT_TIMEOUT_MS` (`10000ms`), and `SLOW_QUERY_THRESHOLD_MS` (`250ms`).
- SQLAlchemy `before_cursor_execute` / `after_cursor_execute` listeners record `total_queries`, `slow_queries`, and `max_query_ms`, exposed via `get_pool_stats()`.
- `lifespan` disposes `engine` cleanly on shutdown.

## Production Connection Budget (`docker-compose.prod.yml`)

| Service | Instances | Pool Size | Max Overflow | Max Connections |
| :--- | :--- | :--- | :--- | :--- |
| FastAPI (`api-1`, `api-2`) | 2 | 6 | 4 | 20 |
| Workers (`worker-1`, `worker-2`) | 2 | 4 | 2 | 12 |
| **Total Application Budget** | **4** | — | — | **32** |

With PostgreSQL 16's default `max_connections = 100`, 32 max connections leaves ample headroom for administrative sessions, health checks, and migrations.

## Migration 008 & Indexes

`_migration_008_sprint_12_distributed` creates `distributed_jobs`, `transactional_outbox`, `idempotency_records`, `distributed_locks`, and tenant/status composite indexes (`idx_dist_jobs_status_next`, `idx_dist_jobs_tenant_created`, `idx_outbox_status_next`, `idx_outbox_tenant_time`).
