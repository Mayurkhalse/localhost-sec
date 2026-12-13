# Sprint 06.1 — Attack-Chain Correlation Validation

**Date:** 2026-12-14

## 1. Correlation Key & Cross-Range Isolation

`CorrelationEngine` (`backend/app/aegis/correlation_engine.py`) groups detections deterministically by:
`{scope_id}:{source_id}:{target_service}:{technique_id}:{window_id}` (when `tenant_id` or `range_id` is present in telemetry `metrics`) or `{source_id}:{target_service}:{technique_id}:{window_id}` when unscoped.

Verified in `test_sprint_06_1_cross_range_correlation_isolation`:
- Identical `source_id`, `target_service`, `technique_id`, and timestamp from `range-alpha` and `range-beta` produce **two distinct `SecurityIncident` records** with isolated `correlation_key` prefixes (`range-alpha:...` vs `range-beta:...`).
- `correlate_attack_chain(db, source_id, scope_id=...)` aggregates only incidents belonging to the requested scope when `scope_id` is provided.
- `IncidentDetectionLink` records link detections to incidents without duplicate counting when `det.deduplicated` is `True`.
