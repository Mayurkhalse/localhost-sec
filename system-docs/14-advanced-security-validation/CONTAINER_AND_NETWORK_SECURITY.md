# Container & Network Security Audit

## Production Compose Hardening (`docker-compose.prod.yml` & `deploy/nginx.conf`)

Verified by `test_production_compose_security_hardening_invariants`:

- **Internal-Only Data Tier:** `postgres`, `redis`, and `neo4j` expose **zero** host `ports:` and attach exclusively to `bastionx-internal` (`internal: true`).
- **Single Edge Ingress:** Only `nginx` (`nginx:1.27-alpine`) binds `"8000:8000"` on `bastionx-edge`.
- **Least Privilege & Filesystem Hardening:**
  - `cap_drop: ALL` across all 7 services.
  - `security_opt: no-new-privileges:true` across all 8 services (including `nginx`).
  - `read_only: true` with bounded `tmpfs: /tmp` on `redis`, `api-1`, `api-2`, `worker-1`, `worker-2`.
  - Zero `docker.sock` mounts in `docker-compose.prod.yml`.
- **Dev vs Prod Differences:** `docker-compose.yml` exposes local development ports (`5433`, `6380`, `7475`, `7688`) for workstation debugging and is preserved intact.
