# BastionX — Investigation, Attack Graph & Defense Governance Guide

## 1. Attack Graph Intelligence (`Investigations`)
- Clicking **Build Attack Graph** calls `POST /api/v1/attack-graph/build`.
- **Neo4j 5 Live vs PostgreSQL Fallback:** When Neo4j 5 (`bolt://localhost:7688`) is reachable, `AttackGraphService` persists scoped `AttackNode` and relationship edges (`ORIGINATED_FROM`, `TARGETS`, `MAPS_TO`, `ENRICHED_BY`) and the UI displays `NEO4J LIVE` (observed: `46 nodes · 75 edges · 25 paths`, `151 scoped relationships`). If Neo4j is down, it returns a `PostgreSQL` fallback graph marked `degraded=true`.

## 2. Investigation Workbench & Predictive Intelligence
- **Run Investigation** (`POST /api/v1/investigations`) links incidents, threat intelligence, behavioral anomalies, and AI hypotheses into a persisted `InvestigationRecord`.
- **Predictive Intelligence vs Observed Anomalies:** Observed anomalies record statistical `z-score` deviations from baselines, whereas attack-path predictions forecast likely next MITRE techniques/targets with confidence scores (not pre-evaluated for statistical predictive accuracy unless benchmarked).

## 3. DDPS `Ω1–Ω5` & Human Approval (`Policy stack`)
- **8 Defense Action Heads** are constrained by 5 mandatory invariants:
  - `Ω1 & Ω2`: Zero Auth/RBAC Bypass.
  - `Ω3`: Bounded Blast Radius & Service Continuity.
  - `Ω4`: Automatic Rollback on `>80%` error rate.
  - `Ω5`: Audit & Human Approval Requirement for high-impact actions.
- **Human Approval Queue:** Displays pending `ActionApproval` items. Only `SECURITY_OPERATOR` or `ADMIN` can click **Approve Action** or **Reject Action** (`ANALYST` and `VIEWER` do not see approve actions and receive `403` from backend). Expired, rejected, duplicate, or cross-tenant executions are rejected server-side.
