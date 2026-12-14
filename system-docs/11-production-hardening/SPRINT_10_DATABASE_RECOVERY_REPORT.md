# Sprint 10 — Database Durability & Disaster Recovery Report

## 1. Live PostgreSQL 16 Backup & Clean-DB Restore Test
- **Backup Command:** `docker exec localhost-postgres pg_dump -U postgres -d localhost_db -f /tmp/s10_backup.sql`
- **Measured Backup Time:** `0.212s`
- **Restore Command:** `psql -U postgres -d bastionx_restore_test -v ON_ERROR_STOP=1 -f /tmp/s10_backup.sql`
- **Measured Restore Time (RTO):** `1.139s`
- **Row-Count Parity (`organizations | investigation_records | action_approvals | defense_executions | enterprise_audit_events | retention_policies`):**
  - Source (`localhost_db`): `201|55|1179|284|750|24`
  - Restored (`bastionx_restore_test`): `201|55|1179|284|750|24` (**100% match**)
- **RPO / RTO Targets:** `RPO <= 15m` (scheduled `pg_dump`/WAL), `RTO <= 5m` (measured `1.35s` total dump+restore on current dataset).

## 2. Redis 7 Restart & Recovery
- **Test:** `docker restart localhost-redis` -> `redis-cli ping` -> `PONG` in `0.652s`.
- Authoritative PostgreSQL records remained unaffected; threat-intelligence cache degrades to bounded in-memory LRU and reconstructs on subsequent lookups.
- Production compose enables `--appendonly yes --maxmemory 256mb --maxmemory-policy allkeys-lru`.

## 3. Neo4j 5 Outage Fallback & Recovery
- **Test:** `docker restart localhost-neo4j` (`9.87s`) + `test_sprint_10_neo4j_outage_fallback_and_recovery`:
  - During Neo4j outage (`_get_sync_neo4j_driver() -> None`), `AttackGraphService.build_graph()` returns `degraded=True`, `neo4j_backed=False` using PostgreSQL fallback.
  - After Neo4j recovery, `build_graph()` idempotently reconstructs scoped `AttackNode` graphs (`degraded=False`, `neo4j_backed=True`).
