# Distributed Operations & Recovery Runbook

## 1. Starting the Multi-Instance Stack

```bash
docker compose -f docker-compose.prod.yml up -d --build
```

Verify edge proxy health:
```bash
curl -fsS http://127.0.0.1:8000/api/v1/health/ready
```

## 2. Redis Outage Recovery

- **Symptom:** `/api/v1/health/ready` reports `"redis": "degraded"` (HTTP `200`); `transactional_outbox` accumulates `FAILED` rows with backoff.
- **Impact:** Cross-instance WebSocket fan-out pauses, cache falls back to miss, rate limiting fails open; PostgreSQL approvals, executions, jobs, and audit writes remain durable.
- **Recovery:** Restore Redis; `RedisTelemetryBroker` reconnects automatically and workers drain pending/failed `transactional_outbox` rows via `dispatch_pending`.

## 3. Worker Crash & Stuck Job Recovery

- **Mechanism:** `BackgroundJobRecord` leases expire after `60s` (`lease_expires_at < now`). Surviving workers automatically reclaim expired `CLAIMED`/`RUNNING` jobs with an incremented `fencing_token`.
- **Poison Jobs:** Jobs exceeding `max_attempts` transition to `DEAD_LETTER` and are visible via `GET /api/v1/distributed/jobs` and `GET /api/v1/distributed/metrics`.

## 4. Outbox Retention Cleanup

Invoke `outbox_service.purge_dispatched(db, older_than_days=30)` via scheduled maintenance to bound `transactional_outbox` table growth.
