# Sprint 08.2 — Defense Approval & Execution Authorization

## 1. Defense Approval Isolation (`routes_approvals.py`)
- Added `_approval_belongs_to_tenant()` and `_assert_approval_tenant_access()` checking the linked `SecurityIncident.correlation_key` prefix (`<tenant_id>:%`).
- Enforced tenant filtering on `GET /api/v1/approvals/pending` and HTTP `403` cross-tenant denial on:
  - `GET /api/v1/approvals/{approval_id}`
  - `POST /api/v1/approvals/{approval_id}/approve`
  - `POST /api/v1/approvals/{approval_id}/reject`
  - `GET /api/v1/approvals/{approval_id}/audit`

## 2. Cyber-Range Execution Isolation (`routes_cyber_range.py`)
- Added `_assert_range_tenant_access()` verifying that `CyberRange.created_by` belongs to an `ACTIVE` `OrganizationMembership` in `user.tenant_id`.
- Enforced across `GET /{range_id}`, `GET /{range_id}/topology`, `GET /{range_id}/containers`, `POST /{range_id}/start`, `POST /{range_id}/stop`, and `DELETE /{range_id}`.

## 3. Verification Evidence
- `test_sprint_08_2_defense_approval_cross_tenant_isolation` (`PASSED`): Org B operator cannot list, read, approve, reject, or audit Org A's pending defense approval (`403`), while Org A's operator succeeds (`200`).
- `test_sprint_08_2_defense_execution_cross_tenant_isolation` (`PASSED`): Org B operator receives `403` across all 6 cyber-range inspection/lifecycle endpoints for Org A's range, while Org A's operator retains `200`.
