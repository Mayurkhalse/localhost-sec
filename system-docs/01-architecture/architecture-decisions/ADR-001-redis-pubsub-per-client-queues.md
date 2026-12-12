# ADR-001: Redis Pub/Sub with Per-Client Bounded Queues

- **ADR Number:** ADR-001
- **Title:** Redis Pub/Sub with Per-Client Bounded `asyncio.Queue`s for WebSocket Telemetry
- **Date:** 2026-12-12
- **Status:** Accepted (Implemented in Sprint 01)

## Context
The initial WebSocket implementation (`websocket_handler.py`) polled a shared 500-element `in_memory_event_buffer` list by index (`current_count > last_sent_count`). Once 500 events accumulated, `pop(0)` kept `len(buffer) == 500`, permanently freezing telemetry delivery for all connected clients.

## Decision
Use a single async Redis Pub/Sub subscriber task (`_redis_subscriber_loop`) in `RedisTelemetryBroker` that fans out events to independent per-client `asyncio.Queue(maxsize=WS_CLIENT_QUEUE_SIZE)` instances, using a `drop_oldest` overflow policy and explicit local fan-out degraded mode when Redis is offline.

## Alternatives Considered
- **Unbounded per-client queues:** Rejected due to OOM risk from slow clients.
- **Disconnecting slow clients immediately:** Rejected to keep dashboard telemetry resilient under transient browser stalls.

## Consequences
- **Positive:** Eliminates the 500-event freeze, isolates slow clients, and supports multi-client streaming.
- **Negative / Trade-offs:** Slow clients may miss older intermediate ticks when `WS_CLIENT_QUEUE_SIZE` overflows.

## Security Implications
Events are scoped by `experiment_id` when specified on the WebSocket path; no authentication is currently enforced on `/ws/v1/*`.

## Related Components
- `backend/app/telemetry/redis_broker.py`
- `backend/app/api/websocket_handler.py`
- `backend/app/main.py`

## References
- `backend/tests/test_redis_websocket.py`
