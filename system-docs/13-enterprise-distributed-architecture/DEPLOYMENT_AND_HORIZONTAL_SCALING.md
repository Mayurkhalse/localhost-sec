# Deployment & Horizontal Scaling

## Multi-Instance Production Profile (`docker-compose.prod.yml` + `deploy/nginx.conf`)

- **Edge Proxy (`nginx`):** `nginx:1.27-alpine` on port `8000` load-balances HTTP and WebSocket (`/ws/`) traffic across `api-1:8000` and `api-2:8000` with `Upgrade` / `Connection` headers and `3600s` WebSocket read/send timeouts.
- **API Tier (`api-1`, `api-2`):** Two independent FastAPI containers with distinct `BASTIONX_INSTANCE_ID`s, shared `BASTIONX_AUTH_SECRET`, `read_only: true`, `cap_drop: ALL`, `no-new-privileges:true`, and internal-only database/Redis/Neo4j networking (`bastionx-internal`).
- **Worker Tier (`worker-1`, `worker-2`):** Two independent worker containers running `python -m backend.app.distributed.worker` with distinct `BASTIONX_WORKER_ID`s.

## Scaling & Production Limitations

- API and worker tiers scale independently by adjusting container replicas and `POSTGRES_POOL_SIZE` / `POSTGRES_MAX_OVERFLOW` within PostgreSQL's `max_connections`.
- **Single-Host Limitation:** Docker Compose provides process-level horizontal scale on a single host; true multi-host high availability requires managed/replicated PostgreSQL, Redis Sentinel/Cluster, and an external orchestrator (e.g., Kubernetes) across availability zones.
