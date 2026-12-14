# Redis & Neo4j Recovery

## Redis 7 Persistence & Recovery

- Production Compose configures Redis with `--appendonly yes --maxmemory 256mb --maxmemory-policy allkeys-lru` on volume `bastionx-redis-data`.
- When Redis restarts or is unreachable:
  - `RedisTelemetryBroker` and `RedisCoordinator` enter `degraded_mode = True`; `/api/v1/health/ready` reports `"redis": "degraded"` (HTTP `200`).
  - PostgreSQL remains authoritative for `distributed_jobs`, `transactional_outbox`, `distributed_locks`, and `OrganizationMembership`.
  - When Redis recovers, `RedisTelemetryBroker` reconnects automatically and workers drain `FAILED` outbox rows.

## Neo4j 5 Recovery & Degraded Mode

- Production Compose mounts `bastionx-neo4j-data:/data` for graph persistence.
- When Neo4j is unavailable (`test_neo4j_degraded_state_fallback`), `AttackGraphService.build_graph` falls back safely to PostgreSQL correlation records (`degraded=True, neo4j_backed=False`).
