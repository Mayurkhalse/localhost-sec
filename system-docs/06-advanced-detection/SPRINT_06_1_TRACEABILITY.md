# Sprint 06.1 — Traceability Matrix

**Date:** 2026-12-14

| Capability | Implementation | Test | Actual Evidence | Result |
|---|---|---|---|---|
| Detection rules (`T1078`, `T1021`, `T1611` + baseline 5) | `backend/app/aegis/detection_engine.py` | `test_sprint_06_detection_intel.py`, `test_sprint_06_1_assurance.py` | All 8 MITRE rules unique, deterministic, active | PASS |
| Rule governance | `DetectionEngine.set_rule_enabled`, `register_rule`, `routes_intelligence.py` | `test_detection_rule_governance_and_duplicate_rejection`, `test_sprint_06_1_rbac_and_input_validation_on_intelligence_routes` | Thread-safe toggles, duplicate rejection, RBAC 403 for `VIEWER`/`ANALYST` (audit log is in-memory `deque`) | PASS |
| Risk scoring | `backend/app/aegis/risk_scoring.py` | `test_risk_scoring_boundaries_and_invalid_inputs` | Deterministic heuristic `[0, 100]`, exact tiers, rejects `NaN`/`inf`/`bool` | PASS |
| Attack-chain correlation | `backend/app/aegis/correlation_engine.py` | `test_sprint_06_advanced_detection_e2e.py`, `test_sprint_06_1_cross_range_correlation_isolation` | Multi-stage correlation + cross-range `scope_id` isolation persisted in PostgreSQL | PASS |
| Threat intelligence providers | `backend/app/intelligence/{provider,service}.py` | `test_provider_validation_all_14_cases` | Local offline dataset + 14 mocked external validation/error/expiration/conflict cases | PASS (mocked external) |
| Redis cache | `backend/app/intelligence/cache.py` | `test_sprint_06_detection_intel.py`, `test_cache_lru_eviction_ttl_scope_and_concurrency` | Live Redis caching + TTL + invalidation + error tracking | PASS |
| LRU fallback | `backend/app/intelligence/cache.py` | `test_cache_lru_eviction_ttl_scope_and_concurrency` | Bounded `OrderedDict` eviction, TTL expiration, scope isolation, thread safety | PASS |
| MITRE enrichment & AI fencing | `backend/app/ai_security/{mitre_context,context_builder,prompt_builder}.py` | `test_intel_prompt_injection_fenced_and_error_not_cached`, `test_live_provider_aegis_to_defense_e2e_and_injection` | 8 MITRE techniques, intel fenced inside `<UNTRUSTED_TELEMETRY_DATA>`, injection detected | PASS |
| RBAC | `backend/app/auth/security.py`, `routes_intelligence.py`, `routes_aegis.py` | `test_sprint_06_1_rbac_and_input_validation_on_intelligence_routes` | `401` unauth, `403` `VIEWER`/`ANALYST`, `200` `SECURITY_OPERATOR` | PASS |
| Frontend integration | `frontend/src/services/api.ts`, `PolicyStackView.tsx` | `npm run lint/typecheck/test/build`, Playwright E2E | Real API wiring, loading/error states, risk badges, MITRE matrix | PASS |
