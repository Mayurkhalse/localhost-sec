# Distributed State & Process-Local Audit

## Process-Local State Audit Matrix

| Component | Previous State | Classification | Sprint 12 Resolution |
| :--- | :--- | :--- | :--- |
| WebSocket `ConnectionManager` & `ClientSubscription` | Process-local `Set`, no `tenant_id` | Shared coordination needed | Redis Pub/Sub fan-out + `tenant_id` & `user_id` bound to each `ClientSubscription` + `seen_event_ids` dedup |
| Background work / Autonomous workflows | In-request / process-local | Must be shared & durable | PostgreSQL `distributed_jobs` with `FOR UPDATE SKIP LOCKED`, leases, fencing tokens |
| Critical event delivery | Direct Redis Pub/Sub only | Must be durable | PostgreSQL `transactional_outbox` committed atomically with audit/job writes + async dispatch + replay |
| Workflow execution concurrency | Un-locked ORM read in `execute_approved_workflow` | Must be concurrency-safe | PostgreSQL `FOR UPDATE` row lock preventing concurrent multi-instance execution |
| Rate limiting | None / local | Must be shared | Redis `check_rate_limit` across API instances for `/api/v1/ai/*` & `/api/v1/autonomous/explain` |
| Lock ownership | In-memory `threading.Lock` | Must be distributed | `RedisCoordinator.acquire_fenced_lock` backed by PostgreSQL `distributed_locks` monotonic fencing tokens |
| JWT signing secret | Ephemeral per-process fallback in dev | Must be shared across instances | Shared `BASTIONX_AUTH_SECRET` enforced across `api-1` and `api-2` |
| Per-client WS `asyncio.Queue` | Process-local bounded queue | Safe local optimization | Kept bounded (`WS_CLIENT_QUEUE_SIZE=100`) with drop-oldest overflow |
