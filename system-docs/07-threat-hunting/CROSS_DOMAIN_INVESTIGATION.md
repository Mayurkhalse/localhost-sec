# Cross-Domain Investigation

Implemented in [investigation_service.py](../../backend/app/threat_hunting/investigation_service.py).
- Unifies AEGIS incidents, Threat Intelligence lookups, Proactive Hunts, Behavioral Anomalies, Attack Graph construction, and optional Domain C AI enrichment.
- Separates `confirmed_evidence`, `correlated_evidence`, `external_intelligence`, `ai_hypotheses`, and `unverified_assumptions`.
- Persists `InvestigationRecord`, `InvestigationEvidence`, and `InvestigationAuditRecord`.
