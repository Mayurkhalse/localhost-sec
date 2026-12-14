# Sprint 08.2 — Neo4j Cross-Tenant Graph Isolation

## 1. Controls Enforced
- **Scoped Graph Nodes & Relationships:** Every Neo4j `AttackNode` and relationship in `backend/app/threat_hunting/attack_graph.py` carries `scope_id` (`tenant_id`).
- **Explicit `cleanup_scope()` Guard:** `AttackGraphService.cleanup_scope()` now rejects empty, `"default"`, and `"*"` scope strings with `ValueError` so cleanup can never target shared or unscoped graph nodes.
- **Route-Level Cross-Tenant Rejection (`routes_hunting.py`):** `POST /api/v1/attack-graph/build` enforces server-side tenant scope via `_resolve_tenant_scope()` and returns HTTP `403` if a multi-tenant user supplies an `incident_id` belonging to another tenant.
- **PostgreSQL Fallback Parity:** When Neo4j is unavailable (`_get_sync_neo4j_driver() -> None`), `build_graph()` filters `SecurityIncident.correlation_key` by `<scope>:%` and sets `degraded=True`, `neo4j_backed=False`.

## 2. Verification Evidence
- `test_sprint_08_2_neo4j_cross_tenant_graph_isolation` (`PASSED`): Verified 3-org isolation, idempotent re-ingestion, HTTP `403` on forged `scope_id` and cross-tenant `incident_id`, `ValueError` on unsafe `cleanup_scope("default" | "*")`, and preservation of Org B graph nodes after `cleanup_scope(org_a)`.
- `test_sprint_08_2_postgresql_fallback_graph_isolation` (`PASSED`): Verified identical cross-tenant isolation and empty results for cross-tenant `incident_id` under PostgreSQL fallback.
