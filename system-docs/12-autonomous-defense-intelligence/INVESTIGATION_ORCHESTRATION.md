# Durable Autonomous Investigation Orchestration

## Purpose

`AutonomousInvestigationOrchestrator` (`backend/app/autonomous/orchestrator.py`) coordinates cross-domain investigation, forecasting, strategy comparison, and Human Approval queuing with durable PostgreSQL state (`AutonomousWorkflowRecord`).

## Controlled Autonomy Levels

| Level | Order | Executed Stages |
| :--- | :--- | :--- |
| `OBSERVE` | 0 | Correlate investigation (`InvestigationService.run_investigation`) |
| `INVESTIGATE` | 1 | `OBSERVE` + `AttackProgressionForecaster.generate_forecasts` |
| `RECOMMEND` | 2 | `INVESTIGATE` + `DefenseStrategyEvaluator.evaluate_strategies` |
| `REQUEST_APPROVAL` | 3 | `RECOMMEND` + `DefenseStateMachine.propose_defense` -> `WAITING_FOR_APPROVAL` |
| `EXECUTE_APPROVED` | 4 | Post-approval verification via `POST /workflows/{id}/execute-approved` |

## Reliability & Idempotency

- `(tenant_id, idempotency_key)` is unique-indexed (`uq_autonomous_wf_tenant_idem`). Duplicate submissions return the persisted workflow without re-running side effects.
- Workflows persist `steps_completed`, `partial_results`, `approval_id`, and `execution_id` across stages.
- `WAITING_FOR_APPROVAL`, `QUEUED`, or `RUNNING` workflows can be cancelled via `POST /workflows/{id}/cancel`; `COMPLETED` workflows cannot be cancelled.
- Replay prevention rejects a second `execute-approved` call once `execution_id` is recorded.
