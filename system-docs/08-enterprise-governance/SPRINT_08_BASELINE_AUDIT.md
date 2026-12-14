# Sprint 08 — Enterprise Multi-Tenant Baseline Audit

**Date:** 2026-12-14
**Branch:** `main` (`4c93163`, matching `origin/main` with passing remote CI `49255134695`)
**Tag:** `v0.7.0` (immutable)

## 1. Existing Ownership & Isolation Gaps

1. **Missing Organization & Tenant Identity:** `User`, `Role`, and `UserRole` (`backend/db/models.py`) have no `Organization` or `OrganizationMembership` tables. `AuthenticatedUser` (`backend/app/auth/security.py`) carries no `tenant_id`.
2. **Client-Supplied Scope:** Sprint 07 endpoints (`/api/v1/hunting/*`, `/api/v1/attack-graph/*`, `/api/v1/investigations/*`, `/api/v1/aegis/anomalies/*`) accept `scope_id` from request parameters without server-side tenant membership validation.
3. **In-Memory Rule Audit:** `DetectionEngine._rule_audit_log` uses an in-memory `deque(maxlen=200)` that is lost on process restart.
4. **Investigation Collaboration:** `InvestigationRecord` lacks explicit `owner_username`, `assigned_analysts`, `priority`, `internal_notes`, and closure metadata.
5. **Data Retention:** No configurable, tenant-scoped retention policy or dry-run/archival/legal-hold lifecycle mechanism exists.

## 2. Sprint 08 Target Architecture

- Extend PostgreSQL ORM with `Organization`, `OrganizationMembership`, `EnterpriseAuditEvent`, `RetentionPolicy`, and `InvestigationCollaboration` via Migration `006_sprint_08_enterprise_governance`.
- Derive `tenant_id` server-side in `get_current_user` (validating `X-Organization-ID` against active `OrganizationMembership` and failing closed with `403` on unauthorized or suspended orgs).
- Enforce server-side `tenant_id` across hunting, attack graphs, behavioral anomalies, investigations, threat-intel cache, WebSockets, durable audit logs, and retention jobs.
