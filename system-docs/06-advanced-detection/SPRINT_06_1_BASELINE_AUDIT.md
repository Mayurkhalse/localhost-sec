# Sprint 06.1 — Baseline Audit & Remediated Defects

**Date:** 2026-12-14
**Branch:** `main`
**Scope:** Independent adversarial verification of Sprint 06 (AEGIS extended rules, rule governance, risk scoring, attack-chain correlation, threat intelligence, Redis/LRU cache, Domain C AI enrichment, RBAC APIs, frontend, and CI).

---

## 1. Defects Identified & Remediated

| ID | Component | Original Defect | Remediation |
|---|---|---|---|
| `S61-01` | `backend/app/intelligence/provider.py` | External responses did not validate `reputation` enum, rejected neither `NaN`/bool confidence nor empty `{}`/non-dict JSON, lacked explicit `status` (`ok`/`degraded`/`error`/`expired`), and ignored `expires_at`/future-dated timestamps. | Added `VALID_INDICATOR_TYPES`, `VALID_REPUTATIONS`, `_safe_confidence()`, `_parse_iso_dt()`, `_sanitize_text()`, explicit `status`, expiration enforcement, future-dated clamping, and bounded 429/5xx/timeout handling. |
| `S61-02` | `backend/app/intelligence/service.py` | Transient `external_error` responses were cached for full `300s` TTL; conflicting local vs external results were not surfaced transparently; missing input validation on `indicator` and `indicator_type`. | Validated `indicator` (`1..512`) and `indicator_type`; prevented caching of non-`ok` (`error`/`degraded`/`expired`) results; surfaced conflicting sources with `status="degraded"` and combined attribution. |
| `S61-03` | `backend/app/intelligence/cache.py` | Cache keys lacked provider-scope isolation; Redis hits did not update `freshness_seconds` or enforce `expires_at`; Redis errors were swallowed without counters; `max_entries` silently floored at `8`. | Added `scope` namespace in `_cache_key()`, `_is_expired()` check on Redis/LRU hits, `redis_errors` + `degraded` + `evictions` in `stats()`, and `max(1, int(max_entries))`. |
| `S61-04` | `backend/app/aegis/risk_scoring.py` | `max(0.0, min(1.0, float("nan")))` silently turned `NaN` into `1.0`, `bool` was cast to `1.0`/`0.0`, and unparseable strings raised `ValueError`. | Added `_safe_unit_float()` and `_safe_pos_int()` rejecting `bool`, `NaN`, `inf`, `-inf`, and invalid strings cleanly. |
| `S61-05` | `backend/app/aegis/detection_engine.py` | `register_rule()` allowed duplicate `rule_id` overwrite; `set_rule_enabled()` lacked thread lock. | Added `self._rule_lock` and duplicate `rule_id` `ValueError` check. |
| `S61-06` | `backend/app/aegis/correlation_engine.py` | `corr_key` lacked `range_id`/`tenant_id` scoping, allowing cross-range collisions on identical `source_id` + `target_service`. | Added `scope_id` propagation from `TelemetryEvent.metrics` (`tenant_id`/`range_id`) into `DetectionOutput.scope_id` and `corr_key`, plus `scope_id` filtering in `correlate_attack_chain()`. |
| `S61-07` | `backend/app/auth/security.py`, `routes_intelligence.py`, `routes_aegis.py` | `ANALYST` had `defense:propose`, allowing analysts to toggle detection rules and invalidate cache; `/lookup` lacked `indicator_type` validation; `/detections` and `/incidents` lacked pagination parameters. | Added `intelligence:manage` exclusively to `ADMIN` and `SECURITY_OPERATOR`; enforced HTTP 400 on invalid `indicator_type`; added bounded `limit`/`offset` query parameters on `/detections` and `/incidents`. |
| `S61-08` | `backend/app/ai_security/prompt_builder.py` | `scan_prompt_injections()` did not inspect `context.intel_enrichment` payloads. | Included `json.dumps(context.intel_enrichment)` in `scan_prompt_injections()`. |
| `S61-09` | `frontend/src/components/PolicyStackView.tsx` | Threat intel lookup lacked loading state, empty-input validation, and error/degraded visual badge. | Added `intelLoading`, empty-input guard, and amber degraded/error styling. |
| `S61-10` | `.github/workflows/ci.yml` | Sprint 06 modules were absent from explicit Ruff/Mypy CI file lists. | Added `risk_scoring.py`, `routes_intelligence.py`, and `backend/app/intelligence/*.py` to Ruff lint, Ruff format, and Mypy CI steps. |

---

## 2. Known Architectural Limitations (Documented Explicitly)

1. **Detection Rule Audit Log Durability:** `DetectionEngine._rule_audit_log` is an in-memory `deque(maxlen=200)`. Rule enable/disable state and audit entries do not survive process restarts.
2. **Heuristic Risk Scoring:** `RiskScoringEngine` is a deterministic heuristic prioritization calculator, **not** a statistically calibrated risk prediction model.
3. **External Threat Intelligence:** `ConfiguredExternalIntelProvider` is disabled by default (`BASTIONX_INTEL_EXTERNAL_ENABLED=false`). External HTTP failure modes (429, 500, timeout, malformed JSON, expired/future-dated) were verified via mocked HTTP clients, not a live third-party TAXII/STIX feed.
