# Production Deployment Guide

## Prerequisites

1. Copy `.env.production.example` to `.env` and populate all placeholder secrets (`BASTIONX_AUTH_SECRET` >= 32 chars, `BASTIONX_JWT_SECRET`, `POSTGRES_PASSWORD`, `NEO4J_AUTH`, `BASTIONX_BACKUP_HMAC_KEY`).
2. Validate Compose syntax:
   ```bash
   docker compose -f docker-compose.prod.yml config --quiet
   ```
3. Build and start the multi-instance production stack:
   ```bash
   docker compose -f docker-compose.prod.yml up -d --build
   ```
4. Verify liveness and readiness:
   ```bash
   curl -fsS http://127.0.0.1:8000/api/v1/health/live
   curl -fsS http://127.0.0.1:8000/api/v1/health/ready
   ```

## Fail-Closed Startup Guarantees

- `validate_auth_configuration()` aborts startup if `BASTIONX_ENV=production` and `BASTIONX_AUTH_SECRET` is `< 32` characters.
- `validate_database_configuration()` aborts startup if `BASTIONX_STRICT_POSTGRES=true` (or `BASTIONX_ENV=production`) and `DATABASE_URL` points to SQLite or PostgreSQL initialization fails.
