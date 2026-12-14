# Sprint 07.1 — Docker & Deployment Verification

**Date:** 2026-12-14

## Running Services Verified (`docker ps`)

| Service | Image | Status | Ports |
|---|---|---|---|
| `localhost-postgres` | `postgres:16-alpine` | Up 2 days | `5433->5432` |
| `localhost-redis` | `redis:7-alpine` | Up 2 days | `6380->6379` |
| `localhost-neo4j` | `neo4j:5-community` | Up 2 days | `7475->7474`, `7688->7687` |
| `localhost-worker-a..d` | `localhost-sec-worker-{a..d}` | Up 2 days | `8001..8004->8000` |

- `docker compose config --services` validated cleanly (`neo4j`, `postgres`, `redis`, `worker-a..d`).
- Migration `005_sprint_07_threat_hunting_tables` verified against live PostgreSQL 16 (`schema_migrations` table confirmed).
- Fresh `SessionLocal()` reload verified persistence across all 9 Domain 6 tables (`HuntRecord`, `HuntResultRecord`, `BehavioralBaseline`, `AnomalyRecord`, `AttackGraphMetadata`, `InvestigationRecord`, `InvestigationEvidence`, `InvestigationAuditRecord`, `AdaptiveDefenseRecommendation`).
- Docker cyber-range lifecycle verified end-to-end via Playwright (`cyber-range.spec.ts`) and backend E2E suite.
