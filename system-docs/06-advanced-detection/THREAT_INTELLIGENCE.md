# Threat Intelligence & Incident Correlation

- **Providers:** `LocalDatasetIntelProvider` (offline synthetic indicators, zero external calls) and opt-in `ConfiguredExternalIntelProvider` (`BASTIONX_INTEL_EXTERNAL_ENABLED=true`).
- **Cache:** `ThreatIntelCache` backed by Redis (`broker.client`) with bounded in-memory `OrderedDict(maxlen=512)` fallback, TTL expiration, and `invalidate()`.
- **Correlation & Risk:** `CorrelationEngine` groups detections in `300s` windows, aggregates multi-technique attack chains (`correlate_attack_chain()`), enforces `VALID_INCIDENT_TRANSITIONS`, and computes bounded `[0, 100]` `RiskScoreBreakdown` via `RiskScoringEngine`.
