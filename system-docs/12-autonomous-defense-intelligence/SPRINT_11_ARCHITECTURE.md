# Sprint 11 Architecture — Advanced Autonomous Defense Intelligence

## Overview

Sprint 11 extends BastionX with a controlled, evidence-grounded, multi-tenant Autonomous Defense Intelligence layer under `backend/app/autonomous/` and `/api/v1/autonomous/*`. Rather than duplicating existing engines, it orchestrates and builds directly on:

- **AEGIS** (`SecurityIncident`, `DetectionEvent`, `DefenseStateMachine`)
- **DDPS Ω1–Ω5** (`DynamicDefensivePolicyStack.validate_action`)
- **Threat Hunting & Investigation Workbench** (`InvestigationService.run_investigation`, `HuntRecord`, `AnomalyRecord`, `AttackGraph`)
- **Domain A Simulation** (`EvaluationResult`)
- **Domain C AI Security Reasoning** (`AISecurityReasoningService` with Gemma 4 / Gemini API & deterministic fallback)
- **Enterprise Multi-Tenant Governance** (`Organization`, `OrganizationMembership`, `AuditEvent`, `require_permission`)

## Component & Data Flow Diagram

```mermaid
flowchart TD
    UI["InvestigationWorkbench + AutonomousIntelligencePanel"] --> API["/api/v1/autonomous/* (RBAC + Tenant Scope)"]
    API --> ORCH["AutonomousInvestigationOrchestrator"]
    API --> POL["AutonomyPolicyService"]
    API --> FC["AttackProgressionForecaster"]
    API --> ST["DefenseStrategyEvaluator"]
    API --> PE["AdaptivePolicyEvaluator"]
    API --> AI["AISecurityReasoningService (Advisory Only)"]

    ORCH --> INV["InvestigationService"]
    ORCH --> FC
    ORCH --> ST
    ORCH --> DSM["DefenseStateMachine + Human Approval"]
    ST --> DDPS["DDPS Ω1-Ω5"]
    PE --> DDPS
    ORCH --> PG["PostgreSQL (5 Sprint 11 Tables + AuditEvent)"]
```

## Non-Negotiable Safety Invariants

1. **No Unapproved Execution:** Consequential defensive actions cannot execute without an explicit `ActionApproval` (`status == "APPROVED"`), enforced by `AutonomyPolicyService` (`require_human_approval_for_execution = True` cannot be disabled) and `DefenseStateMachine`.
2. **DDPS Ω1–Ω5 Enforcement:** Every strategy evaluation and adaptive policy evaluation passes through `DynamicDefensivePolicyStack.validate_action()`.
3. **Adversarial & Epistemic Provenance:** Forecasts are explicitly labeled `PREDICTED` with missing-evidence and uncertainty disclosures; AI output is strictly advisory (`AI_INFERENCE` vs `DETERMINISTIC_FALLBACK`).
4. **Tenant Isolation:** Every Sprint 11 table carries `tenant_id` (and indexed tenant queries), rejecting cross-tenant lookups with HTTP `403`.
