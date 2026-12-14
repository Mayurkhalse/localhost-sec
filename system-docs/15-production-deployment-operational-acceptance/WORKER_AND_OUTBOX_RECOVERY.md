# Worker & Outbox Recovery

- **Worker Graceful Shutdown:** `DistributedWorkerRunner.stop()` drains the active job on `SIGTERM`/`SIGINT` before exiting.
- **Worker Abrupt Crash:** Claimed jobs carry `lease_expires_at` (`60s`); surviving workers reclaim expired jobs via `FOR UPDATE SKIP LOCKED` with an incremented `fencing_token`. Stale workers cannot commit results.
- **Retry & Dead Letter:** Failed jobs retry with bounded exponential backoff (`min(60, 2 ** attempts)`) and transition to `DEAD_LETTER` after `max_attempts`.
- **Outbox Recovery:** Pending/failed `TransactionalOutboxRecord` rows remain durable in PostgreSQL and dispatch automatically once Redis recovers.
- **Authorization Invariant:** `_revalidate_actor_membership` re-verifies active user & organization membership before executing any job.
