# Distributed WebSockets & Frontend Real-Time Experience

## Backend Multi-Instance Delivery (`backend/app/api/websocket_handler.py`, `backend/app/telemetry/redis_broker.py`)

- **Authentication & Tenant Binding:** `_authorize_ws` validates the JWT, active user status, and active `OrganizationMembership`, returning `{"user_id", "tenant_id", "permissions"}` bound to `ClientSubscription`.
- **Cross-Instance Fan-Out:** All instances subscribe to Redis Pub/Sub and filter locally in `_enqueue_for_client`: events with `tenant_id != "default"` are delivered **only** to subscriptions matching that exact `tenant_id`.
- **Deduplication & Secret Stripping:** `ClientSubscription.seen_event_ids` (`deque(maxlen=256)`) drops duplicate `event_id`s; `build_event_envelope` strips sensitive keys (`password`, `secret`, `token`, `api_key`, `authorization`).
- **Heartbeat & Resynchronization:** Idle streams emit `websocket.heartbeat` every 20s; reconnects passing `?since=<ISO_TIMESTAMP>` replay missed tenant-scoped `TransactionalOutboxRecord` events.

## Frontend Client (`frontend/src/services/api.ts`)

- `subscribeToTelemetry` implements exponential backoff with random jitter (`min(15000, 1000 * 2^attempt) + jitter`), tracks `WsConnectionState` (`connected | reconnecting | disconnected | degraded | resynchronizing`), deduplicates `event_id`s, passes `?since=` on reconnect, and tears down & resets state immediately if the active organization changes.
