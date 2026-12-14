# Distributed Background Workers & Jobs

## Implementation (`backend/app/distributed/jobs.py`, `backend/app/distributed/worker.py`)

- **States:** `PENDING -> CLAIMED -> RUNNING -> COMPLETED | RETRY_WAIT | CANCELLED | DEAD_LETTER`.
- **Idempotent Enqueue:** `BackgroundJobRecord` enforces `UniqueConstraint("tenant_id", "idempotency_key", name="uq_dist_job_tenant_idem")`.
- **Concurrency-Safe Claiming:** `claim_next_job` uses `FOR UPDATE SKIP LOCKED` on PostgreSQL to claim `PENDING` jobs, due `RETRY_WAIT` jobs (`next_run_at <= now`), or expired-lease `CLAIMED`/`RUNNING` jobs (`lease_expires_at < now`), incrementing `fencing_token` and `attempts`.
- **Bounded Retries & Dead Letter:** Failed jobs transition to `RETRY_WAIT` with exponential backoff (`min(60, 2 ** attempts)`) until `attempts >= max_attempts`, then transition to `DEAD_LETTER`.
- **Security Revalidation:** Before executing any claimed job, `_revalidate_actor_membership` verifies the user is active and holds an `ACTIVE` `OrganizationMembership` in `tenant_id`, failing closed if suspended or revoked.
- **Graceful Shutdown:** `DistributedWorkerRunner` handles `SIGTERM` and `SIGINT` to drain the active job cleanly before exiting.
