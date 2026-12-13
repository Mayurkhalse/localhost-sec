# BastionX — Sprint 06 Baseline Audit

**Date:** 2026-12-13
**Branch:** `main` (Baseline commit: `b886ad4`)

---

## 1. Verified Sprint 01–05 Baseline
- **Domain A:** 8-head `NetworkDefenseEnv`, PPO agent, DDPS $\Omega_1$–$\Omega_5$, T1190/T1048 held-out scenarios, PostgreSQL persistence.
- **Domain B:** Isolated Docker `CyberRangeOrchestrator` (`cap-drop ALL`, `no-new-privileges`, CPU/mem/PID limits).
- **AEGIS:** `DetectionEngine` (`T1110`, `T1190`, `T1048`, `T1499`, `T1046`), `CorrelationEngine` (`300s` window, `OPEN/INVESTIGATING/CONTAINED/RESOLVED/REOPENED`), `DefenseStateMachine` (DDPS + Human Approval + Execution + `ApprovalAuditLog`).
- **Domain C:** Provider-independent `AIModelProvider` (`gemma-4-26b-a4b-it`), evidence grounding, prompt-injection fencing, deterministic fallback.
- **Platform (Sprint 05/05.1):** `PlatformOrchestrator`, `/api/v1/platform/*`, `/api/v1/health/{live,ready,detailed}`, `X-Correlation-ID`, JWT/RBAC WebSockets (`/ws/v1/platform/events`).

---

## 2. Sprint 06 Gaps & Implementation Plan
1. **Detection Rules:** Add `T1078` (suspicious login/valid accounts), `T1021` (unusual internal connection/lateral movement), and `T1611` (container resource/escape anomaly) with rule versioning, enable/disable, threshold tuning, audit log, and pipeline metrics.
2. **Risk Scoring & Correlation:** Add explainable `RiskScoringEngine` (`0–100` bounded score), incident status transition API, and multi-technique context enrichment.
3. **Threat Intelligence:** Add `ThreatIntelProvider` abstraction (`LocalDatasetIntelProvider` + opt-in `ConfiguredExternalIntelProvider`) with Redis-backed `ThreatIntelCache` (TTL + bounded LRU fallback), treating external intel as untrusted data.
4. **AI & Frontend SecOps:** Pass risk & threat-intel context inside `<UNTRUSTED_TELEMETRY_DATA>`, add `/api/v1/intelligence/*` routes, and surface detection filtering, risk prioritization, intel lookup, and MITRE coverage in the React dashboard.
