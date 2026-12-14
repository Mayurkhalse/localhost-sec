# Adaptive Policy Evaluation & Governance

## Purpose

`AdaptivePolicyEvaluator` (`backend/app/autonomous/policy_evaluator.py`) provides offline evaluation, gated promotion, and rollback for candidate defense policy configurations while keeping trained `.pt` checkpoints immutable.

## Lifecycle State Machine

```mermaid
stateDiagram-v2
    [*] --> EVALUATED: DDPS + safety + held-out floor pass
    [*] --> REJECTED: DDPS violation / bypass_auth / disable_ddps / floor fail
    EVALUATED --> PROMOTED: Admin promote (organization:manage)
    PROMOTED --> ROLLED_BACK: Admin rollback (organization:manage)
```

## Safety Gates

- Rejects any candidate policy attempting `bypass_auth`, `disable_ddps`, invalid `DefensiveActionProposal` fields, DDPS Ω1–Ω5 violations, `simulated_error_rate > 0.80`, or `held_out_availability < 0.70`.
- `REJECTED` policies cannot be promoted (`ValueError` -> HTTP `400`).
- Promotion and rollback require `organization:manage` RBAC permission and emit `AuditEvent` records.

## Endpoints

- `POST /api/v1/autonomous/policies/evaluate`
- `POST /api/v1/autonomous/policies/{policy_eval_id}/promote`
- `POST /api/v1/autonomous/policies/{policy_eval_id}/rollback`
- `GET /api/v1/autonomous/policies?limit=25`
