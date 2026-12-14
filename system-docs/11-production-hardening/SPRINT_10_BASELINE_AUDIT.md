# Sprint 10 — Baseline Audit

## 1. Git Baseline & Protected Files
- **Branch:** `main` at `913e3c1` (`docs(sprint-09.3): add complete UI acceptance and readiness reports`), `HEAD == origin/main`.
- **Protected Local Files Preserved:** `docker-compose.yml`, `.env`, `models/checkpoints/*.pt`, `frontend/test-results/`, `frontend/dist/`.

## 2. Production-Readiness Gaps Identified
1. **Deployment (`docker-compose.yml`, `Dockerfile`):** `Dockerfile` executed as `root` without `HEALTHCHECK`; `docker-compose.yml` exposed DB/Redis/Neo4j ports on `0.0.0.0` with dev credentials and no AOF persistence, resource limits, or `cap_drop`.
2. **PostgreSQL Pooling & Fail-Closed (`backend/db/postgres.py`):** Missing `pool_recycle` and `BASTIONX_STRICT_POSTGRES` mode (dev SQLite fallback could mask DB outages in production).
3. **Observability (`backend/app/main.py`):** `/api/v1/health/detailed` lacked Neo4j, background workers, and DB connection pool diagnostics, and lacked an aggregated latency/error metrics endpoint (`/api/v1/observability/metrics`).
