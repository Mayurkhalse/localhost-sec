# Sprint 08.1 — Tenant Isolation Report

**Date:** 2026-12-14

## Remediated Gaps & Verified Isolation
1. **Behavioral Anomalies (`routes_aegis.py`):** Added `_aegis_tenant_scope()` on `/anomalies/evaluate` and `/anomalies` so multi-tenant users cannot evaluate or query another tenant's `scope_id`.
2. **Adaptive Defense (`routes_aegis.py`):** Added cross-tenant ownership verification on `/adaptive-defense/recommend` when `investigation_id` is supplied.
3. **Threat Intel Cache (`intelligence/service.py`, `routes_intelligence.py`):** Propagated `scope=user.tenant_id` into `lookup()` and `invalidate()` so cached IOCs are isolated per tenant.
4. **Threat Hunting (`routes_hunting.py`):** Enforced `_resolve_tenant_scope(user, scope_id)` on `execute_hunt()`.
5. **3-Tenant Verification (`test_sprint_08_1_security_assurance.py`):** Verified across `org1`, `org2`, `org3` covering hunts, anomalies, attack graphs, investigations, adaptive defense, audit logs, org members, and cache isolation.
