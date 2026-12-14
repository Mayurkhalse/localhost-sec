# Autonomy & Approval Security Model

## Controlled Autonomy Ceiling

`AutonomyPolicyService` (`backend/app/autonomous/orchestrator.py`) enforces per-tenant autonomy ceilings stored in `autonomy_policies`:

- Default ceiling when unconfigured: `REQUEST_APPROVAL`.
- `require_human_approval_for_execution` is hardcoded to remain `True`; attempts to disable it via `PUT /api/v1/autonomous/autonomy-policy` fail with `ValueError` (HTTP `400`).
- Updating the ceiling requires `organization:manage` RBAC permission (`ADMIN`).
- Requesting a workflow above the tenant's `max_autonomy_level` fails closed with `PermissionError` (HTTP `403`).

## Execution & Replay Prevention

- `POST /api/v1/autonomous/workflows/{workflow_id}/execute-approved` requires `defense:execute` permission (`SECURITY_OPERATOR` or `ADMIN`).
- Rejects execution if `max_autonomy_level != "EXECUTE_APPROVED"`, if `ActionApproval.status` is `PENDING`, `REJECTED`, or `EXPIRED` (HTTP `403`), or if `workflow.execution_id` is already populated (HTTP `400` replay prevention).

## Multi-Tenant Isolation

- Every resource (`AttackForecastRecord`, `StrategyEvaluationRecord`, `PolicyEvaluationRecord`, `AutonomousWorkflowRecord`, `AutonomyPolicyRecord`) is scoped by `tenant_id` derived from authenticated `OrganizationMembership`.
- Cross-tenant read, workflow execution, or incident analysis fails with HTTP `403`.
- Revoked or suspended memberships fail closed at `get_current_user()`.
