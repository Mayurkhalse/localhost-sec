# Behavioral Anomaly Detection

Implemented in [behavioral_detection.py](../../backend/app/aegis/behavioral_detection.py) (`behav-v1`).
- **Algorithm:** Deterministic Welford online mean/variance baselines (`BehavioralBaseline`) scoped by `(scope_id, entity, metric_name)`.
- **Safeguards:**
  - `None`, `bool`, `NaN`, `Inf`, and non-numeric values return `status="MISSING_TELEMETRY"` (never classified as normal).
  - Cold-start (`sample_count < 5`) returns `status="COLD_START"` with `confidence=0.0`.
  - Duplicate `event_id` returns `status="DUPLICATE"` without inflating baselines or anomaly scores.
  - Baselines are isolated per `scope_id` (`range_id` / `tenant_id`).
