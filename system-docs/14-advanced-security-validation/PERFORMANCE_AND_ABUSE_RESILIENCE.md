# Performance & Abuse Resilience Report

## Abuse & Load Controls Verified

- **Login Rate Limiting:** `POST /api/v1/auth/login` enforces distributed Redis rate limiting (`429` + `Retry-After`) across API instances (`test_oversized_body_login_rate_limit_and_validation_hardening`).
- **AI Endpoint Rate Limiting:** `POST /api/v1/ai/*` and `POST /api/v1/autonomous/explain` enforce shared IP-scoped Redis rate limiting (`60`/min default).
- **Oversized Request Guard:** `Content-Length > 2MB` returns `413 Payload Too Large` before parsing.
- **Multi-Instance Concurrency Benchmarks (from Sprint 12 Audit Suite):**
  - 25 concurrent WebSocket clients (`api-1` & `api-2`): `25/25 ok`, `p50=42.8ms`, `p95=55.7ms`, `p99=57.4ms`.
  - 50 concurrent WebSocket clients (`api-1` & `api-2`): `50/50 ok`, `p50=60.7ms`, `p95=88.2ms`, `p99=90.3ms`.
  - PostgreSQL pool stats post-load: `total_queries=134`, `slow_queries=0`, `max_query_ms=8.91ms`.
