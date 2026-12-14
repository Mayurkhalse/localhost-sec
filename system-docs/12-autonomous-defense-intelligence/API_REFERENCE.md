# Sprint 11 API Reference (`/api/v1/autonomous/*`)

All endpoints require Bearer JWT authentication and enforce tenant scoping from the authenticated security context.

| Method | Path | Permission | Purpose |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/autonomous/forecasts/generate` | `investigations:create` | Generate predicted MITRE progression forecasts |
| `GET` | `/api/v1/autonomous/forecasts` | `incidents:view` | List tenant-scoped forecasts (marks expired rows `EXPIRED`) |
| `POST` | `/api/v1/autonomous/strategies/evaluate` | `defense:propose` | Evaluate candidate 8-head strategies under DDPS Ω1–Ω5 |
| `GET` | `/api/v1/autonomous/strategies` | `incidents:view` | List tenant-scoped strategy evaluations |
| `POST` | `/api/v1/autonomous/policies/evaluate` | `investigations:create` | Offline evaluate candidate adaptive policy |
| `POST` | `/api/v1/autonomous/policies/{policy_eval_id}/promote` | `organization:manage` | Promote an `EVALUATED` policy |
| `POST` | `/api/v1/autonomous/policies/{policy_eval_id}/rollback` | `organization:manage` | Roll back a `PROMOTED` policy |
| `GET` | `/api/v1/autonomous/policies` | `incidents:view` | List adaptive policy evaluations |
| `POST` | `/api/v1/autonomous/workflows` | `investigations:create` | Start or idempotently retrieve a durable workflow |
| `GET` | `/api/v1/autonomous/workflows` | `incidents:view` | List tenant-scoped workflows |
| `GET` | `/api/v1/autonomous/workflows/{workflow_id}` | `incidents:view` | Get single workflow (403 on cross-tenant) |
| `POST` | `/api/v1/autonomous/workflows/{workflow_id}/cancel` | `investigations:create` | Cancel active/waiting workflow |
| `POST` | `/api/v1/autonomous/workflows/{workflow_id}/execute-approved` | `defense:execute` | Verify Human Approval & mark execution complete |
| `GET` | `/api/v1/autonomous/autonomy-policy` | `incidents:view` | Get tenant autonomy ceiling policy |
| `PUT` | `/api/v1/autonomous/autonomy-policy` | `organization:manage` | Update tenant autonomy ceiling (approval stays enforced) |
| `POST` | `/api/v1/autonomous/explain` | `defense:propose` | Advisory AI explanation with strict evidence provenance |
