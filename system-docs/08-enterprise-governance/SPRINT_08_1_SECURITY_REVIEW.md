# Sprint 08.1 — Security Review

**Date:** 2026-12-14

- **Critical Gaps Found & Fixed:** Closed client-supplied `scope_id` bypasses in `/api/v1/aegis/anomalies/*`, missing `investigation_id` tenant check in `/api/v1/aegis/adaptive-defense/recommend`, unscoped threat-intel cache in `/api/v1/intelligence/{lookup,cache/invalidate}`, stale-JWT bypass after membership revocation in `get_current_user()`, and WebSocket revocation check in `_authorize_ws()`.
- **Remaining Tooling Note:** `bandit` CLI is not installed in `.venv` (Ruff, Mypy, and adversarial E2E suites passed).
