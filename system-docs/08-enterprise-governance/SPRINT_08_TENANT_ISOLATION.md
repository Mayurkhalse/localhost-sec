# Sprint 08 — Multi-Tenant Isolation Architecture

**Date:** 2026-12-14

## Enforcement Model
1. **Server-Side Identity Derivation:** `get_current_user()` in [security.py](../../backend/app/auth/security.py) derives `tenant_id` and `org_id` from active `OrganizationMembership` rows in PostgreSQL.
2. **Header Verification (`X-Organization-ID`):** Multi-organization users may select an active organization via `X-Organization-ID`, which is verified against `Organization.status == "ACTIVE"` and `OrganizationMembership.status == "ACTIVE"`. Unauthorized or suspended organization headers fail closed with HTTP `403`.
3. **Scope Enforcement (`_resolve_tenant_scope`):** In [routes_hunting.py](../../backend/app/api/routes_hunting.py) and [routes_enterprise.py](../../backend/app/api/routes_enterprise.py), multi-tenant users cannot override `tenant_id` via client-supplied `scope_id` (HTTP `403` on mismatch).
4. **Verified Isolation Boundaries:** Cross-tenant hunts, attack graphs, investigations, collaboration updates, organization member listings, audit queries, and retention jobs all deny cross-tenant access (`403` / scoped filtering).
