# Incident Correlation & Lifecycle

1. Detections are correlated deterministically by `(source_id, target_service, technique_id, window_id)` into `SecurityIncident` rows in PostgreSQL.
2. `GET /api/v1/aegis/incidents` includes explainable `risk_score`, `priority_tier`, and `risk_breakdown`.
3. `POST /api/v1/aegis/incidents/{incident_id}/status` enforces `OPEN -> INVESTIGATING -> CONTAINED -> RESOLVED -> REOPENED`.
4. `GET /api/v1/aegis/incidents/chain/{source_id}` aggregates multi-stage progression across techniques.
