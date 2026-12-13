# Sprint 07 — Baseline Architecture Audit

**Date:** 2026-12-14
**Branch:** `main` (head `15a913f`, no prior release tags; target Sprint 07 semantic version: `v0.7.0`)

---

## 1. Existing Reusable Capabilities

- **AEGIS (`backend/app/aegis/`):** 8 versioned MITRE rules (`T1110`, `T1190`, `T1048`, `T1499`, `T1046`, `T1078`, `T1021`, `T1611`), `CorrelationEngine` (scoped by `tenant_id`/`range_id`), `RiskScoringEngine` (`0–100`), and `DefenseStateMachine` (DDPS Ω1–Ω5 + `ActionApproval` + `ApprovalAuditLog` + `DefenseExecution`).
- **Threat Intelligence (`backend/app/intelligence/`):** `ThreatIntelligenceService`, `LocalDatasetIntelProvider`, opt-in `ConfiguredExternalIntelProvider`, `ThreatIntelCache` (Redis + bounded LRU).
- **Domain C AI (`backend/app/ai_security/`):** `AISecurityService`, `GemmaProvider` (`gemma-4-26b-a4b-it`), `SecurityContextBuilder`, `prompt_builder.py` (`<UNTRUSTED_TELEMETRY_DATA>` fencing), `evidence_validator.py`, `fallback.py`, and `audit.py`.
- **Neo4j (`backend/db/neo4j_ephemeral.py`):** `EphemeralGraphManager` with fast socket probe, Neo4j 5 `AsyncGraphDatabase`, and explicit degraded/fallback handling.
- **PostgreSQL & Migrations (`backend/db/{models,migrations}.py`):** 18+ ORM tables and idempotent `MIGRATIONS` runner (`schema_migrations`).
- **Auth/RBAC (`backend/app/auth/security.py`):** `VIEWER`, `ANALYST`, `SECURITY_OPERATOR`, `ADMIN` with JWT HS256 and `require_permission(...)`.

## 2. Missing Capabilities (Sprint 07 Scope)

1. Proactive structured threat hunting (`backend/app/threat_hunting/`): IOC, MITRE, behavioral, historical, cross-source, asset-centric, and incident-related hunts with bounded query/time limits and RBAC.
2. Evidence-backed attack graph intelligence (`backend/app/threat_hunting/attack_graph.py`) with Neo4j 5 integration and explicit degraded state when Neo4j is unavailable.
3. Deterministic behavioral anomaly detection (`backend/app/aegis/behavioral_detection.py`) with cold-start handling, duplicate suppression, and tenant/range-isolated baselines.
4. Unified cross-domain investigation workflow (`backend/app/threat_hunting/investigation_service.py`) separating confirmed evidence from AI hypotheses.
5. Context-aware adaptive defense recommendations (`backend/app/aegis/adaptive_defense.py`) strictly routed through AEGIS → DDPS Ω1–Ω5 → Human Approval → Trusted Execution.
6. Versioned ORM persistence (`HuntRecord`, `HuntResultRecord`, `InvestigationRecord`, `BehavioralBaseline`, `AnomalyRecord`, `AdaptiveDefenseRecommendation`, `InvestigationAuditRecord`, `AttackGraphMetadata`) + Migration `005`.
7. Frontend Investigation Workbench (`ThreatHuntingView.tsx`, `AttackGraphView.tsx`, `InvestigationWorkbench.tsx`) wired to real RBAC-protected backend APIs.

## 3. Architecture Diagram & Security Boundaries

See [sprint-07-threat-hunting.mmd](../01-architecture/diagrams/sprint-07-threat-hunting.mmd).

**Non-negotiable invariants:**
- Hunts, attack graphs, behavioral anomalies, threat intelligence, and AI hypotheses **never** directly execute defense actions or alter authoritative AEGIS severity.
- Cross-range/cross-tenant isolation is enforced via `scope_id` / `range_id` filtering on hunts, baselines, graphs, and investigations.
- Query complexity (max 200 results, max 30-day lookback, max traversal depth 5) is enforced server-side.
