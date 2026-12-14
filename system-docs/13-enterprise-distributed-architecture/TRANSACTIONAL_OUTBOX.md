# Transactional Outbox & Event Reliability

## Implementation (`backend/app/distributed/outbox.py`)

- **Atomic Commit:** `TransactionalOutboxRecord` rows are added to the same SQLAlchemy transaction as business/audit writes (including `EnterpriseAuditService.record_event` and `DistributedJobService.enqueue_job` / `complete_job`).
- **Asynchronous Dispatch:** `outbox_service.dispatch_pending` claims pending/retryable rows (`FOR UPDATE SKIP LOCKED` on PostgreSQL), publishes a standardized envelope (`event_id`, `event_type`, `tenant_id`, `correlation_id`, `timestamp`, `schema_version`, `resource_type`, `resource_id`, `payload`) to `tenant.{tenant_id}.events` via `RedisTelemetryBroker`, and marks them `DISPATCHED` when Redis confirms delivery.
- **Failure & Backoff:** When Redis is offline, rows remain durable in PostgreSQL with exponential backoff (`FAILED`, `next_attempt_at`) until Redis recovers.
- **Replay & Retention:** `list_events_since(db, tenant_id, since_iso)` powers `/api/v1/distributed/events/replay` and WebSocket `?since=` resynchronization, strictly filtered by `tenant_id`. `purge_dispatched` supports retention cleanup.
