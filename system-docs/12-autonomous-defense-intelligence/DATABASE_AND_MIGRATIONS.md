# Database Schema & Migration 007 (Sprint 11)

## ORM Models (`backend/db/models.py`)

1. **`attack_forecasts` (`AttackForecastRecord`)**: `forecast_id` (UUID PK), `tenant_id`, `incident_id`, `investigation_id`, `predicted_technique`, `predicted_tactic`, `supporting_evidence` (JSONB), `missing_evidence` (JSONB), `confidence`, `horizon_hours`, `provenance`, `epistemic_label` (`PREDICTED`), `uncertainty_note`, `explanation`, `status`, `expires_at`, `created_at`.
2. **`strategy_evaluations` (`StrategyEvaluationRecord`)**: `evaluation_id` (UUID PK), `tenant_id`, `incident_id`, `investigation_id`, `strategy_name`, `candidate_strategy` (JSONB), `threat_context` (JSONB), `expected_effectiveness`, `residual_risk`, `operational_impact`, `resource_cost`, `confidence`, `limitations`, `ddps_allowed`, `ddps_reasons` (JSONB), `supporting_evidence` (JSONB), `recommended_approval_required`, `rationale`, `created_at`.
3. **`policy_evaluations` (`PolicyEvaluationRecord`)**: `policy_eval_id` (UUID PK), `tenant_id`, `policy_version`, `baseline_version`, `evaluation_dataset`, `candidate_policy` (JSONB), `metrics` (JSONB), `held_out_metrics` (JSONB), `ddps_passed`, `safety_passed`, `status`, `rejection_reasons` (JSONB), `evaluated_by`, `promoted_by`, `promoted_at`, `rollback_from_id`, `created_at`.
4. **`autonomous_workflows` (`AutonomousWorkflowRecord`)**: `workflow_id` (UUID PK), `tenant_id`, `correlation_id`, `idempotency_key`, `incident_id`, `investigation_id`, `autonomy_level`, `status`, `steps_completed` (JSONB), `partial_results` (JSONB), `error_detail`, `approval_id`, `execution_id`, `created_by`, `created_at`, `updated_at`, with unique constraint `uq_autonomous_wf_tenant_idem(tenant_id, idempotency_key)`.
5. **`autonomy_policies` (`AutonomyPolicyRecord`)**: `policy_id` (UUID PK), `tenant_id` (unique), `max_autonomy_level`, `require_human_approval_for_execution`, `updated_by`, `updated_at`.

## Migration (`backend/db/migrations.py`)

`_migration_007_sprint_11_autonomous_defense` creates all five tables and tenant/status indexes idempotently during `run_migrations()` / `init_db()`.
