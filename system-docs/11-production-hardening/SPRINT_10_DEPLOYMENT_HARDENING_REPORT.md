# Sprint 10 — Docker & Deployment Hardening Report

## 1. Container & Compose Hardening
- **`Dockerfile`:** Added non-root execution user (`bastionx`, UID `10001`), directory ownership, and `HEALTHCHECK` (`curl -fsS http://127.0.0.1:8000/health`).
- **`docker-compose.prod.yml`** (preserves local `docker-compose.yml` untouched):
  - **Network Isolation:** PostgreSQL, Redis, and Neo4j sit on `bastionx-internal` (`internal: true`) with zero host port exposure; only `api` bridges `bastionx-edge` on port `8000`.
  - **Least Privilege & Read-Only:** `cap_drop: [ALL]`, `security_opt: [no-new-privileges:true]`, `read_only: true` + `tmpfs: [/tmp]` on `api` and `redis`.
  - **Resource Limits & Healthchecks:** CPU/memory limits on every container, `restart: unless-stopped`, and `depends_on: condition: service_healthy`.
  - **Strict Production Mode:** `BASTIONX_ENV=production`, `BASTIONX_STRICT_POSTGRES=true`, required `${POSTGRES_PASSWORD}`, `${NEO4J_AUTH}`, `${BASTIONX_JWT_SECRET}`, and configurable `BASTIONX_CORS_ORIGINS`.
  - **Redis Persistence:** `--appendonly yes --maxmemory 256mb --maxmemory-policy allkeys-lru`.
- **Validation:** `docker compose -f docker-compose.prod.yml config --quiet` exited `0` (`PROD_COMPOSE_OK`).
