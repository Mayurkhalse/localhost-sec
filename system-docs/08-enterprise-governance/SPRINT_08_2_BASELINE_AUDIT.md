# Sprint 08.2 — Baseline Audit

## 1. Git Baseline & Protected Files
- **Branch:** `main`
- **Starting Commit:** `00263e2` (`docs(sprint-08.1): add Sprint 08.1 security assurance and verification docs`)
- **Remote Alignment:** `HEAD` matched `origin/main` (`00263e2`), and `v0.7.0` remained intact.
- **Sprint 08.1 Commits Verified:** `f012720` (remediations), `07651d0` (assurance tests), `00263e2` (documentation).
- **Protected Local Files Preserved:** `docker-compose.yml`, `.env`, `models/checkpoints/m1_ppo_policy.pt`, `models/checkpoints/s2_ppo_policy.pt`, `models/checkpoints/s2_1_ppo_policy.pt`, `frontend/test-results/`, `frontend/dist/`.

## 2. Security Closure Gaps Identified
1. **Neo4j & Attack Graph Scope Guards:** `AttackGraphService.cleanup_scope()` did not reject `"default"`, empty, or wildcard `"*"` scopes, and `routes_hunting.py::build_attack_graph` did not explicitly return HTTP `403` when a tenant supplied a cross-tenant `incident_id`.
2. **Defense Approval Isolation (`routes_approvals.py`):** `GET /pending`, `GET /{approval_id}`, `POST /{approval_id}/approve`, `POST /{approval_id}/reject`, and `GET /{approval_id}/audit` lacked tenant-ownership verification against `SecurityIncident.correlation_key`.
3. **Domain B Cyber-Range Ownership (`routes_cyber_range.py`):** `GET`, `topology`, `containers`, `start`, `stop`, and `DELETE` endpoints lacked membership verification against `CyberRange.created_by`.
4. **Atomic Audit Writes (`audit_service.py`):** `record_event()` always committed immediately, preventing callers from participating in rollback-safe single-transaction mutations.
5. **Retention Concurrency (`retention_service.py`):** Concurrent retention workers on PostgreSQL needed row-level locking (`with_for_update(skip_locked=True)`) to prevent overlapping deletes.
6. **WebSocket Tenant Validation (`websocket_handler.py`):** `_authorize_ws()` verified JWT revocation and active membership, but did not validate an explicit `org_id` query parameter or `X-Organization-ID` header against the caller's active `OrganizationMembership`.
