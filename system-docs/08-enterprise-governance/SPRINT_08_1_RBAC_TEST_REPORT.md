# Sprint 08.1 — RBAC & Membership Security Test Report

**Date:** 2026-12-14

- **Multi-Org Role Switching:** Verified `u1` with `ANALYST` in `org1` and `VIEWER` in `org2` receives `ANALYST` permissions in `org1` (`200` on hunt create) and `VIEWER` restrictions in `org2` (`403` on hunt create), while forged `X-Organization-ID: org3` returns `403`.
- **Immediate Revocation & Suspension (`auth/security.py`, `websocket_handler.py`):** When `u2`'s `OrganizationMembership` is marked `REMOVED`, stale JWTs fail closed with HTTP `403` on REST and reject WebSocket connections on `/ws/v1/platform/events` without waiting for token expiration.
- **Role Matrix:** Verified `retention:manage` restricted to `ADMIN`, `defense:approve` restricted to `SECURITY_OPERATOR`/`ADMIN`, and `audit:view` denied to `VIEWER` (`403`).
