# Redis Architecture (`RedisCoordinator`)

## Implementation (`backend/app/distributed/redis_client.py`)

- **Pooled Connections:** `redis.ConnectionPool` with configurable `REDIS_MAX_CONNECTIONS` (default `32`), `REDIS_SOCKET_TIMEOUT` (`1.0s`), `REDIS_CONNECT_TIMEOUT` (`0.5s`), and `retry_on_timeout=True`.
- **Key Namespacing & Security:** `RedisCoordinator.build_key(tenant_id, namespace, key)` produces `bastionx:t:{tenant}:{namespace}:{key}` and rejects unsafe characters or sensitive keywords (`password`, `secret`, `token`, `api_key`, `authorization`).
- **Tenant-Isolated Cache:** `cache_set` embeds `tenant_id` in the serialized JSON envelope; `cache_get` verifies `parsed["tenant_id"] == tenant_id` before returning data, preventing cross-tenant cache reuse.
- **Shared Rate Limiting:** `check_rate_limit` uses atomic Redis `INCR` + `EXPIRE` per `(tenant_id, subject, window_bucket)`.
- **Outage / Degraded Behavior:** When Redis is unreachable, `degraded_mode = True`, cache reads miss safely (`None`), rate limiting fails open without crashing requests, and PostgreSQL remains authoritative for all locks, jobs, and outbox events.
