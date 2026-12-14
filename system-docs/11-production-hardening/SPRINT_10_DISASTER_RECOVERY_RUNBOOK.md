# Sprint 10 — Disaster Recovery Runbook

## 1. PostgreSQL Backup & Restore
### Backup
```bash
docker exec localhost-postgres pg_dump -U postgres -d localhost_db -f /tmp/bastionx_backup.sql
docker cp localhost-postgres:/tmp/bastionx_backup.sql ./bastionx_backup.sql
```
### Restore to Clean Database
```bash
docker cp ./bastionx_backup.sql localhost-postgres:/tmp/bastionx_backup.sql
docker exec localhost-postgres psql -U postgres -c "DROP DATABASE IF EXISTS localhost_db_restore;"
docker exec localhost-postgres psql -U postgres -c "CREATE DATABASE localhost_db_restore;"
docker exec localhost-postgres psql -U postgres -d localhost_db_restore -v ON_ERROR_STOP=1 -f /tmp/bastionx_backup.sql
```
### Verify Row Counts
```sql
SELECT
  (SELECT count(*) FROM organizations) AS orgs,
  (SELECT count(*) FROM investigation_records) AS investigations,
  (SELECT count(*) FROM action_approvals) AS approvals,
  (SELECT count(*) FROM defense_executions) AS executions,
  (SELECT count(*) FROM enterprise_audit_events) AS audit_events,
  (SELECT count(*) FROM retention_policies) AS retention_policies;
```

## 2. Redis Recovery
1. Restart container: `docker restart localhost-redis` (measured recovery: `0.652s`).
2. Verify `redis-cli ping` returns `PONG`.
3. Threat-intel cache and WebSocket Pub/Sub reconnect automatically without PostgreSQL data loss.

## 3. Neo4j Outage & Recovery
1. During outage, `AttackGraphService` serves scoped graphs from PostgreSQL (`degraded=True`, `neo4j_backed=False`).
2. Restart Neo4j: `docker restart localhost-neo4j` (allow ~12–15s for Bolt readiness).
3. Rebuild scoped graphs via `POST /api/v1/attack-graph/build` (idempotent `MERGE`).
