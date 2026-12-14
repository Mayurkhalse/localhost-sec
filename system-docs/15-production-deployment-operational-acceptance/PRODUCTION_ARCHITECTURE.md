# BastionX Production Architecture

## Topology & Service Boundaries

BastionX's production deployment (`docker-compose.prod.yml` + `deploy/nginx.conf` / `deploy/nginx.tls.conf`) separates edge ingress from internal data/compute services:

```mermaid
flowchart LR
    Edge["Internet / LAN"] --> Proxy["Nginx Edge Proxy (:8000 / :443 TLS 1.2+)"]
    Proxy --> API1["FastAPI api-1"]
    Proxy --> API2["FastAPI api-2"]
    API1 --> PG["PostgreSQL 16 (bastionx-internal)"]
    API2 --> PG
    API1 --> Redis["Redis 7 AOF (bastionx-internal)"]
    API2 --> Redis
    API1 --> Neo4j["Neo4j 5 (bastionx-internal)"]
    API2 --> Neo4j
    W1["Distributed Worker worker-1"] --> PG
    W1 --> Redis
    W2["Distributed Worker worker-2"] --> PG
    W2 --> Redis
```

## Security & Scaling Properties

- Only `nginx` exposes host ports (`8000:8000` or `80/443`); `postgres`, `redis`, and `neo4j` are isolated on `bastionx-internal` (`internal: true`).
- All containers drop `ALL` capabilities, enforce `no-new-privileges:true`, and run `read_only: true` (API, worker, Redis) with bounded `tmpfs: /tmp` and CPU/memory limits.
- API instances (`api-1`, `api-2`) and worker instances (`worker-1`, `worker-2`) scale independently.
