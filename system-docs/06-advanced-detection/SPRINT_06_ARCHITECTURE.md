# BastionX — Sprint 06 Advanced Detection & Threat Intelligence Architecture

- **Detection Engine:** [detection_engine.py](../../backend/app/aegis/detection_engine.py) (`8` versioned MITRE rules with enable/disable audit log, deduplication, and latency/throughput metrics).
- **Correlation & Risk Scoring:** [correlation_engine.py](../../backend/app/aegis/correlation_engine.py) & [risk_scoring.py](../../backend/app/aegis/risk_scoring.py) (`0–100` bounded, explainable `P1_CRITICAL`–`P4_LOW` prioritization + multi-technique attack-chain aggregation).
- **Threat Intelligence:** [provider.py](../../backend/app/intelligence/provider.py), [cache.py](../../backend/app/intelligence/cache.py), [service.py](../../backend/app/intelligence/service.py) (`LocalDatasetIntelProvider` + opt-in `ConfiguredExternalIntelProvider` + Redis/bounded-LRU TTL cache).
- **API & UI:** [routes_intelligence.py](../../backend/app/api/routes_intelligence.py), [routes_aegis.py](../../backend/app/api/routes_aegis.py), [PolicyStackView.tsx](../../frontend/src/components/PolicyStackView.tsx).
