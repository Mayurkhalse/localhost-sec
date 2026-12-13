# Sprint 06.1 — Explainable Risk Scoring Validation

**Date:** 2026-12-14

## 1. Classification & Policy Thresholds

`RiskScoringEngine` (`backend/app/aegis/risk_scoring.py`) is a **deterministic heuristic prioritization calculator**, not a statistically calibrated predictive risk model.

Exact implemented tier boundaries:
- `total_score >= 75.0` -> `P1_CRITICAL`
- `total_score >= 55.0` -> `P2_HIGH`
- `total_score >= 35.0` -> `P3_MEDIUM`
- `total_score < 35.0` -> `P4_LOW`

Score components are bounded `[0.0, 100.0]` (`severity <= 40`, `confidence <= 20`, `correlation_density <= 15`, `asset_criticality <= 15`, `intel <= 10`), and every score returns a traceable `factors` list.

## 2. Boundary & Invalid Input Assurance

Verified in `test_risk_scoring_boundaries_and_invalid_inputs`:
- Rejects `None`, `bool` (`True`/`False`), non-numeric strings, negative numbers, `NaN`, `+inf`, `-inf`, and `1e18` without raising or converting `NaN`/`True` into `1.0` confidence.
- Correlation component is capped at `15.0` so repeated events cannot inflate scores indefinitely.
- Threat intelligence contributes at most `10.0` points and never overrides AEGIS severity or authorizes defense execution.
