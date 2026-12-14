# Sprint 13 Security Architecture

## Defense-in-Depth Layers

BastionX enforces security across six independent boundaries so compromise or failure of any single layer does not permit unauthorized execution or cross-tenant data access:

1. **Edge & Transport Layer:** `nginx` reverse proxy (`deploy/nginx.conf`), CORS policy, `Content-Length` payload size guard (`BASTIONX_MAX_BODY_BYTES = 2MB`), and distributed Redis rate limiting on `/api/v1/auth/login` (`120`/min default) and `/api/v1/ai/*` + `/api/v1/autonomous/explain` (`60`/min default).
2. **Authentication & Session Layer:** PBKDF2-HMAC-SHA256 (`200,000` iterations), HS256 JWT with explicit header algorithm pinning (`alg == "HS256"`, `typ == "JWT"`), expiration check, and mandatory `BASTIONX_AUTH_SECRET` (>=32 chars) in production mode.
3. **RBAC & Multi-Tenant Layer:** `get_current_user` and `_authorize_ws` resolve active `OrganizationMembership` server-side from PostgreSQL; suspended/revoked memberships fail closed (`403`).
4. **Distributed Coordination Layer:** Tenant-prefixed Redis keys (`bastionx:t:{tenant}:{ns}:{key}`), sensitive-keyword rejection, PostgreSQL `FOR UPDATE SKIP LOCKED` job claiming, monotonic `fencing_token`s, and atomic `TransactionalOutboxRecord` persistence.
5. **Autonomous Defense & DDPS Ω1–Ω5 Layer:** AI (`gemma-4-26b-a4b-it`) is strictly advisory; every strategy, policy, and defense execution passes through `DynamicDefensivePolicyStack.validate_action` and mandatory Human Approval (`ActionApproval`).
6. **Container & Network Layer:** `docker-compose.prod.yml` isolates `postgres`, `redis`, and `neo4j` on `bastionx-internal` with no public ports, enforcing `cap_drop: ALL`, `no-new-privileges:true`, and `read_only: true` on application/worker/Redis containers.
