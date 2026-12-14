# Distributed Locking & Idempotency

## Mechanisms

1. **PostgreSQL Row Locking (`FOR UPDATE` / `FOR UPDATE SKIP LOCKED`):**
   - `AutonomousInvestigationOrchestrator.execute_approved_workflow` locks the `AutonomousWorkflowRecord` row (`with_for_update()` on PostgreSQL) so concurrent requests across `api-1` and `api-2` serialize cleanly and only one commits execution (`[200, 400]`).
   - `DistributedJobService.claim_next_job` and `TransactionalOutboxService.dispatch_pending` use `FOR UPDATE SKIP LOCKED` so competing workers never double-claim the same row.
2. **Fencing Tokens (`DistributedLockRecord` & `BackgroundJobRecord`):**
   - `RedisCoordinator.acquire_fenced_lock(db, lock_name, owner_id, ttl_seconds)` combines a fast-path Redis lease with an authoritative PostgreSQL `DistributedLockRecord` monotonic `fencing_token`.
   - `BackgroundJobRecord` increments `fencing_token` on every claim; `mark_running`, `complete_job`, and `fail_or_retry_job` reject stale owners whose `(lease_owner, fencing_token)` no longer matches.
3. **Database Unique Constraints & Idempotency:**
   - `uq_dist_job_tenant_idem(tenant_id, idempotency_key)`
   - `uq_autonomous_wf_tenant_idem(tenant_id, idempotency_key)`
   - `uq_idem_tenant_scope_key(tenant_id, scope, idempotency_key)` on `idempotency_records`.
