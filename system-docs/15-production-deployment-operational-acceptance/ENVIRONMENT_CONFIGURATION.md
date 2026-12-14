# Environment Configuration Inventory

| Variable | Dev Default | Prod Requirement | Purpose |
| :--- | :--- | :--- | :--- |
| `BASTIONX_ENV` | `development` | `production` | Enables strict production auth & DB guards |
| `BASTIONX_STRICT_POSTGRES` | `false` | `true` | Forbids SQLite fallback; fails closed on DB error |
| `BASTIONX_AUTH_SECRET` | Ephemeral dev fallback | Required (>=32 chars) | HS256 JWT signing key shared across `api-1`/`api-2` |
| `BASTIONX_CORS_ORIGINS` | `*` | Explicit HTTPS origin(s) | Browser CORS allowlist |
| `DATABASE_URL` | `localhost:5433` | Internal `postgres:5432` | Authoritative PostgreSQL 16 DSN |
| `POSTGRES_POOL_SIZE` / `MAX_OVERFLOW` | `10` / `10` | `6`/`4` (API), `4`/`2` (Worker) | Bounded connection budget (`32` total < `100`) |
| `REDIS_HOST` / `REDIS_PORT` | `localhost:6380` | `redis:6379` | Shared Pub/Sub, rate limit, cache, fast-path leases |
| `BASTIONX_LOGIN_RATE_LIMIT` | `120` | `30` (recommended) | Per-IP login attempts per 60s |
| `BASTIONX_AI_RATE_LIMIT` | `60` | `60` | Per-IP AI endpoint requests per 60s |
| `BASTIONX_MAX_BODY_BYTES` | `2097152` | `2097152` | Max HTTP request `Content-Length` (2 MB) |
| `BASTIONX_BACKUP_HMAC_KEY` | Optional | Recommended | HMAC-SHA256 backup integrity signature key |

See `.env.production.example` for a placeholder-only template.
