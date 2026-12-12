# Data & Storage Architecture

**Status:** `PARTIALLY IMPLEMENTED`

- **PostgreSQL 16 (`backend/db/models.py`, `postgres.py`, `seed.py`):**
  - 20 ORM classes across 5 domains. **7 models** are actively used (`Environment`, `MitreCatalogVersion`, `MitreTechnique`, `MitreMapping`, `AttackScenario`, `SimulationRun`, `EvaluationResult`), **3** are seeded once (`User`, `Role`, `UserRole`), and **10** are unused at runtime (`TelemetryMetric`, `SecurityObservation`, `TechniqueDetection`, `TrainingRun`, `RLAction`, `ActionApproval`, `SecurityViolation`, `DefenseAction`, `DefencePolicy`, `GemmaReport`).
  - Falls back to `sqlite:///:memory:` when PostgreSQL is unreachable. No Alembic migrations exist (`Base.metadata.create_all`).
- **Neo4j 5 Ephemeral Graph (`backend/db/neo4j_ephemeral.py`):**
  - Hydrates run-scoped `ContainerNode`s, computes BFS blast radius, and purges via `DETACH DELETE` on stop/cancel. Falls back to in-memory dict + BFS when Neo4j is offline.
  - Known gap: `seed.py` `AttackScenario.target_service` (`auth_svc`, `edge_gw`, `runner`, `app_svc`, `app_gw`) mismatches `NetworkTopology` (`auth_service`, `edge_gateway`, `ci_runner`, `application_service`, `app_gateway`).
- **Redis 7 (`backend/app/telemetry/redis_broker.py`):**
  - Async Pub/Sub subscriber + sync publisher with bounded per-client `asyncio.Queue`s and explicit local degraded mode.

**Related:** [database-architecture.mmd](../01-architecture/diagrams/database-architecture.mmd), [DATABASE_ARCHITECTURE.md](../DATABASE_ARCHITECTURE.md), [ADR-002](../01-architecture/architecture-decisions/ADR-002-hybrid-postgres-neo4j-storage.md)
