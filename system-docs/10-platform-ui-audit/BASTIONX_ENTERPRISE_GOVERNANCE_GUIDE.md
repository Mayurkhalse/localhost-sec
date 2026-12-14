# BastionX — Enterprise Governance & Multi-Tenancy Guide

## 1. Multi-Tenant Identity & RBAC
- **Organizations & Memberships:** Users belong to organizations via `OrganizationMembership` (`ACTIVE`, `SUSPENDED`, `REMOVED`). Every request carrying `X-Organization-ID` (or WebSocket `org_id`) is checked server-side against PostgreSQL membership status.
- **Role Hierarchy:**
  - `ADMIN`: Full access (`audit:view`, `retention:manage`, `defense:approve`, `defense:propose`, `incidents:view`, `cyber_range:manage`).
  - `SECURITY_OPERATOR`: Defense approval, cyber-range lifecycle, hunting, investigations (`retention:manage` excluded).
  - `ANALYST`: Threat hunting, investigations, audit viewing, defense proposal (`defense:approve` and `retention:manage` excluded).
  - `VIEWER`: Read-only (`incidents:view`, `telemetry:view`); receives `403` on Enterprise Audit Explorer, Retention Policies, Hunt creation, and Defense approval/execution.

## 2. Enterprise Audit Explorer & Retention Policies (`Investigations` -> Enterprise Panel)
- **Audit Explorer (`GET /api/v1/enterprise/audit`):** Persists durable `EnterpriseAuditEvent` records with secret redaction (`[REDACTED]`) and optional single-transaction atomicity (`commit=False`). Verified `403` for `audit_viewer` and `200` for `audit_admin`.
- **Retention Policies (`GET /api/v1/enterprise/retention/policies`, `POST /api/v1/enterprise/retention/execute`):** Supports **Dry Run**, **Legal Hold**, bounded batching (`<= 500`), and PostgreSQL `FOR UPDATE SKIP LOCKED` concurrency protection.
