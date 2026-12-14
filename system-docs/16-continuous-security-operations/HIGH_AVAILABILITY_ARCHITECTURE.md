# High Availability Architecture

---

## 1. Multi-Instance Topology

Defined in [docker-compose.prod.yml](../../docker-compose.prod.yml) and fronted by the Nginx upstream configuration:

| Tier | Services | Coordination / Durability |
| :--- | :--- | :--- |
| Reverse Proxy | `nginx` | Round-robin / passive health check across `api-1`, `api-2`; WebSocket upgrade support |
| Stateless API | `api-1`, `api-2` | Shared PostgreSQL + Redis pub/sub; no correctness-critical process-local state |
| Distributed Workers | `worker-1`, `worker-2` | PostgreSQL transactional outbox + Redis distributed locks/fencing |
| Primary Datastore | `postgres` (PostgreSQL 16) | `wal_level=replica`, `archive_mode=on`, `archive_timeout=60`, `bastionx-wal-archive` |
| Coordination & Cache | `redis` | Authenticated Redis for Pub/Sub, rate limiting, and distributed locks |
| Graph Store | `neo4j` | Tenant-isolated attack graph persistence with graceful degradation |
| Monitoring | `prometheus`, `alertmanager` | Scrapes `api-1` & `api-2` `/metrics`, routes alerts to `/api/v1/ops/alerts/webhook` |

---

## 2. Validation Status

- `docker compose config --quiet`: **PASSED** (exit code 0).
- `docker compose -f docker-compose.prod.yml --env-file .env.production.example config --quiet`: **PASSED** (`PROD_COMPOSE_VALID`).
- Two-instance live failover verified in `test_sustained_mixed_load_and_chaos_resilience`: terminating `chaos-2` (`api-2`) left `chaos-1` (`api-1`) serving `/api/v1/health/ready` with `HTTP 200`.
