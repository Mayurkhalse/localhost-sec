# Autonomous Defense Safety Audit

## Verified Safety Invariants

1. **Advisory-Only AI:** `POST /api/v1/autonomous/explain` delegates to `AISecurityReasoningService.analyze_incident(..., strict_evidence=True)` and never creates `DefenseExecutionRecord` rows (`test_ai_prompt_injection_cannot_bypass_ddps_or_execute`).
2. **Autonomy Ceiling Enforcement:** `AutonomyPolicyService.update_policy` rejects `require_human_approval_for_execution=False` (`400`), and `AutonomousInvestigationOrchestrator.start_or_get_workflow` rejects requests exceeding `max_autonomy_level` (`403`).
3. **DDPS Ω1–Ω5 & Approval Gate:** `DefenseStrategyEvaluator`, `AdaptivePolicyEvaluator`, and `DefenseStateMachine.propose_defense` validate against `DynamicDefensivePolicyStack`. `execute_approved_workflow` rejects `PENDING`/`REJECTED`/`EXPIRED` approvals (`403`) and replays (`400`).
4. **Policy Governance:** Promoting or rolling back adaptive policies requires `organization:manage` (`ADMIN`); `REJECTED` policies cannot be promoted.
