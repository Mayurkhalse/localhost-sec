# Sprint 07.1 — Security & RBAC Audit

**Date:** 2026-12-14

## Verified Boundaries
1. **Authentication & RBAC:** `VIEWER` denied (`403`) on hunt creation/execution, investigation creation, anomaly evaluation, and adaptive defense proposals; `ANALYST` denied (`403`) on defense approval decisions and intelligence rule toggles; `SECURITY_OPERATOR` approval transitions execution to `EXECUTED` and rejects duplicates (`400`/`409`).
2. **Cross-Range Isolation:** Enforced via `scope_id` across hunts (`403` on mismatch), investigations (`403` on mismatch), behavioral baselines, and Neo4j `AttackNode` records.
3. **Input & Traversal Bounds:** `lookback_hours <= 720`, `limit <= 200`, `query_spec <= 4096` bytes, `max_depth <= 5`, `MAX_GRAPH_NODES = 100`.
4. **AI & Defense Boundary:** Telemetry prompt-injection payloads fenced inside `<UNTRUSTED_TELEMETRY_DATA>`; authoritative AEGIS severity preserved; adaptive defense proposals routed strictly through DDPS Ω1–Ω5 and Human Approval.
5. **Credential Hygiene:** Health endpoints, CI logs, and error responses never expose API keys or Neo4j/Postgres credentials.
