# BastionX — Sprint 07 Architecture (`v0.7.0`)

See [sprint-07-threat-hunting.mmd](../01-architecture/diagrams/sprint-07-threat-hunting.mmd).

## Components
- **Threat Hunting Engine:** [engine.py](../../backend/app/threat_hunting/engine.py) (`ThreatHuntingEngine`, `HuntQueryService`, `HuntExecutionService`, `HuntHistoryService`)
- **Attack Graph Intelligence:** [attack_graph.py](../../backend/app/threat_hunting/attack_graph.py) (`AttackGraphService` backed by `EphemeralGraphManager` / Neo4j 5 with explicit PostgreSQL degraded fallback)
- **Behavioral Anomaly Detection:** [behavioral_detection.py](../../backend/app/aegis/behavioral_detection.py) (`BehavioralAnomalyEngine`)
- **Cross-Domain Investigation:** [investigation_service.py](../../backend/app/threat_hunting/investigation_service.py) (`InvestigationService`)
- **Adaptive Defense Intelligence:** [adaptive_defense.py](../../backend/app/aegis/adaptive_defense.py) (`AdaptiveDefenseService`)
- **APIs & UI:** [routes_hunting.py](../../backend/app/api/routes_hunting.py), [routes_aegis.py](../../backend/app/api/routes_aegis.py), [InvestigationWorkbench.tsx](../../frontend/src/components/InvestigationWorkbench.tsx)
- **Persistence:** Domain 6 ORM models in [models.py](../../backend/db/models.py) and Migration `005` in [migrations.py](../../backend/db/migrations.py).
