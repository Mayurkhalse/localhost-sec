# Sprint 08.2 — WebSocket Authentication & Tenant Isolation

## 1. Controls Enforced (`websocket_handler.py`)
- `_authorize_ws()` validates:
  1. JWT signature and expiration.
  2. `User.is_active` in PostgreSQL.
  3. Explicit `org_id` query parameter or `X-Organization-ID` header (when provided and not `"default"`): verifies `Organization.status == "ACTIVE"` and an `ACTIVE` `OrganizationMembership` for `(org_id, user_id)`.
  4. Revoked/removed memberships fail closed with WebSocket close code `1008`.
  5. Active role's permissions satisfy `telemetry:view`.

## 2. Verification Evidence
- `test_sprint_08_2_websocket_revocation_and_tenant_isolation` (`PASSED`):
  - Authorized Org A member connects to `/ws/v1/platform/events?token=...&org_id=<org_a>`.
  - Forged `org_id=<org_b>` is rejected on both `/api/v1/ws/telemetry` and `/ws/v1/platform/events`.
  - After setting `OrganizationMembership.status = "REMOVED"`, the previously valid JWT is immediately rejected on WebSocket handshake.
