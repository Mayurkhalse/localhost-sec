# Rolling Deployment & Rollback

## Verified Rolling Upgrade & Rollback (`test_rolling_upgrade_rollback_and_100_client_slo`)

1. `api-1` and `api-2` run behind `nginx` (`deploy/nginx.conf` with `max_fails=3 fail_timeout=15s`).
2. During an upgrade of `api-2` (or simulated failure where `api-2` terminates), `api-1` continues serving `200 OK` on `/api/v1/health/ready`.
3. Rolling `api-2` back restores full 2-instance capacity with shared PostgreSQL and Redis state intact.
4. Workers drain active jobs on `SIGTERM`/`SIGINT` (`test_worker_graceful_stop_drains_cleanly`); any interrupted job is safely reclaimed via lease expiry (`lease_expires_at < now`).

## Migration & Rollback Policy

- Migrations in `backend/db/migrations.py` are additive and idempotent (`IF NOT EXISTS`).
- Destructive schema rollbacks are never automated; use forward-fix migrations or restore from the pre-upgrade backup.
