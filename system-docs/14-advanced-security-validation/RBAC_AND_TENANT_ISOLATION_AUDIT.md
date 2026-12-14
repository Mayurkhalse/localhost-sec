# RBAC & Multi-Tenant Isolation Audit

## Scope

Audited role permissions (`VIEWER`, `ANALYST`, `SECURITY_OPERATOR`, `ADMIN`) and tenant boundaries across organizations, members, incidents, investigations, forecasts, strategies, policies, approvals, executions, jobs, outbox replay, audit events, retention, and WebSockets.

## Verified Adversarial Controls (`backend/tests/security/test_auth_rbac_and_api_security.py`)

- **Org ID Spoofing:** `ana_b` (member of `org_b`) supplying `X-Organization-ID: org_a` receives HTTP `403`.
- **Privilege Escalation:** `VIEWER` attempting `POST /api/v1/enterprise/orgs` or `POST /api/v1/distributed/jobs` receives HTTP `403`.
- **Cross-Tenant IDOR:** `ana_b` attempting `GET` or `POST .../cancel` on `org_a`'s workflow receives HTTP `403`.
- **Suspended Membership:** Suspending `ana_a`'s `OrganizationMembership` immediately causes subsequent API calls to return HTTP `403`.
- **Multi-Tenant E2E Parity:** Verified across Sprint 08.1, 08.2, 11, and 12 E2E suites.
