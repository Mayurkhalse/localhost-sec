# BastionX — AEGIS & Threat Intelligence Guide

## 1. AEGIS Detection & Correlation (`Policy stack` & `Investigations`)
- **Detection Rules:** `DetectionEngine` evaluates structured telemetry events against versioned rules (`T1190`, `T1110`, `T1078`, `T1021`, `T1611`, `T1499`, `T1059`, `T1046`, `T1048`) to produce `TechniqueDetection` rows.
- **Correlation & Risk Scoring:** `CorrelationEngine` groups related detections by `(scope, source_id)` into `SecurityIncident` records and computes bounded explainable risk scores (`0–100`).
- **Behavioral Detection:** `BehavioralDetectionService` compares live metrics (e.g., `app_api.rps`) against baselines and flags statistical anomalies (`z >= 3.0`, e.g., `z=172.69` observed in UI) as `AnomalyRecord` entries.

## 2. Threat Intelligence (`Investigations` & Backend Enrichment)
- **Indicator Lookup:** Enriches `ip`, `domain`, `hash`, and `url` indicators using the local dataset and optional external provider.
- **Tenant-Scoped Caching:** Both Redis and the bounded in-memory LRU cache namespace keys by `(indicator, indicator_type, scope)`, preventing cross-tenant leakage.
- **Proactive Threat Hunting:** Users with `ANALYST+` permissions select a hunt type (`IOC Hunt`, `MITRE Technique`, `Asset-Centric`, `Behavioral`, `Historical Sweep`) and click **Create & Execute Hunt** (`POST /api/v1/hunting/hunts`, `POST /api/v1/hunting/hunts/{id}/execute`). Live browser test returned `6 matches (15 ms)` for `198.51.100.42`.
