# Sprint 07 — Security Review

## Verified Security Controls
1. **Authentication & RBAC:** All `/api/v1/hunting/*`, `/api/v1/attack-graph/*`, `/api/v1/investigations/*`, `/api/v1/aegis/anomalies/*`, and `/api/v1/aegis/adaptive-defense/*` routes enforce JWT authentication and RBAC (`VIEWER` receives `403` on hunt creation/execution, investigation creation, anomaly evaluation, and adaptive defense proposals; `ANALYST` receives `403` on approval decisions).
2. **Cross-Range Isolation:** `scope_id` is enforced on hunts, behavioral baselines, attack graphs, and investigations (`403` on cross-range access).
3. **Query & Traversal Bounds:** `lookback_hours <= 720`, `limit <= 200`, `query_spec <= 4096` bytes, `max_depth <= 5`, `MAX_GRAPH_NODES = 100`.
4. **Defense Boundary:** Hunts, attack graphs, anomalies, and AI hypotheses cannot execute defenses or bypass DDPS Ω1–Ω5 and Human Approval.
5. **Redis / Neo4j / Event Delivery:** Event publishing via `broker.publish_event("aegis.hunts", ...)` is transient pub/sub (not guaranteed durable replay); Neo4j unavailability returns explicit `degraded=True` without fabricating edges.
