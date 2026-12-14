# Attack Progression Forecasting

## Purpose

`AttackProgressionForecaster` (`backend/app/autonomous/forecaster.py`) consumes persisted AEGIS incidents, threat hunting records, behavioral anomalies, and threat intelligence within the authenticated tenant scope to forecast plausible next MITRE ATT&CK techniques.

## Epistemic Guarantees

- Every forecast row carries `epistemic_label = "PREDICTED"` so predicted transitions are never presented as confirmed events.
- `supporting_evidence` records concrete database references (`incident:<id>`, `hunt:<id>`, `anomaly:<id>`).
- `missing_evidence` explicitly lists absent telemetry sources (for example, missing host/process telemetry or absent lateral-movement logs).
- `uncertainty_note` discloses low-confidence priors when evidence is sparse.
- `expires_at` enforces bounded forecast validity (`1..168` hours). `list_forecasts()` dynamically marks expired records as `status = "EXPIRED"`.

## Endpoints

- `POST /api/v1/autonomous/forecasts/generate` (`incidents:view` / `investigations:create`)
- `GET /api/v1/autonomous/forecasts?limit=25` (`incidents:view`)
