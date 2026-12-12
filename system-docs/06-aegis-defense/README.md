# AEGIS — Adaptive Elastic Guard & Intelligent Security

**Status:** `PARTIALLY IMPLEMENTED` (Catalog & mapping implemented; runtime detection/correlation/plugins not implemented)

## Implemented Components
- **MITRE STIX 2.1 Importer:** `backend/mitre/importer.py` ingests `Containers`-platform techniques from `backend/mitre/data/enterprise-attack.json` and binds `backend/mitre/aegis-mapping.json` into `MitreCatalogVersion`, `MitreTechnique`, and `MitreMapping` in PostgreSQL.
- **MITRE API:** `backend/app/api/routes_mitre.py` (`/api/mitre/techniques`, `/techniques/{id}`, `/coverage`, `/import`).

## Planned Components (Not Yet Implemented — Per [aegis_modular_defense.md](../aegis_modular_defense.md))
- `EventNormalizer`, `DetectionEngine` (threshold/signature detectors), and `CorrelationEngine`.
- 5-state `DefenseStateMachine` (`NORMAL → GUARDED → ADAPTIVE → CONTAINMENT → RECOVERY`).
- Pluggable `DefenseModule` adapters (`TrafficShield`, `RateLimiter`, `IdentityGuard`, `SessionGuardian`, `NetworkSegmentation`, `IsolationEngine`).
- Scenarios for `T1498`, `T1613`, `T1046`, `T1550`, `T1552`, `T1610`, `T1525`, `T1611`, `T1496` (currently `planned` in `aegis-mapping.json`).

**Related:** [aegis-defense-architecture.mmd](../01-architecture/diagrams/aegis-defense-architecture.mmd), [MITRE.md](../MITRE.md)
