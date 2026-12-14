# TLS, Network & Secret Management

## Transport Security (`deploy/nginx.conf`, `deploy/nginx.tls.conf`)

- `deploy/nginx.tls.conf` configures TLS 1.2 and TLS 1.3 (`ssl_protocols TLSv1.2 TLSv1.3`), HTTP-to-HTTPS `301` redirect, `Strict-Transport-Security`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, and `wss://` WebSocket upgrade proxying (`proxy_read_timeout 3600s`).
- `deploy/nginx.conf` provides the HTTP edge configuration with security headers for local/upstream TLS-terminated deployments.
- **Trust Boundary:** Only the edge proxy sets `X-Forwarded-Proto` and `X-Request-ID`; backend rate limiters do not trust client-supplied `X-Organization-ID` headers.

## Secret Management

- Zero secrets in source control, container images, logs, or health endpoints.
- Production secrets are injected at runtime via environment variables / Docker Compose `.env` (no external Vault/KMS is claimed unless integrated separately).
- Secret rotation: rotate `BASTIONX_AUTH_SECRET` during a planned maintenance window (existing JWTs expire within 1h TTL); rotate `POSTGRES_PASSWORD` and `NEO4J_AUTH` via rolling restart after updating DB credentials.
