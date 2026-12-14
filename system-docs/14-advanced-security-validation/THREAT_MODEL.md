# BastionX Security Threat Model (STRIDE)

| Threat Category | Adversary / Entry Point | Target Asset | Mitigation Verified | Residual Risk |
| :--- | :--- | :--- | :--- | :--- |
| **Spoofing** | Forged/tampered JWT (`alg: none`), spoofed `X-Organization-ID` | Auth & tenant boundary | Explicit `alg=="HS256"` pinning + HMAC-SHA256 + DB `OrganizationMembership` lookup | Low |
| **Tampering** | Malicious job payload, Redis message injection, prompt injection in telemetry | Worker, WebSocket, AI | Worker membership revalidation, envelope secret stripping, untrusted-data fencing + DDPS Ω1–Ω5 | Low |
| **Repudiation** | Unlogged policy/approval/execution actions | Audit trail | Append-only `EnterpriseAuditEvent` + atomic `TransactionalOutboxRecord` | Low |
| **Information Disclosure** | Cross-tenant IDOR, cache collision, error stack leakage | Tenant incidents, forecasts, WS events | Server-side `tenant_id` scoping on all queries, cache `tenant_id` check, `403` fail-closed | Low |
| **Denial of Service** | Login brute force, AI endpoint spam, oversized JSON bodies | API & DB pool | Distributed Redis rate limits (`429`), `2MB` body guard (`413`), `statement_timeout=10s` | Medium (single-host edge) |
| **Elevation of Privilege** | `VIEWER`/`ANALYST` calling admin/operator routes, AI auto-execution | Autonomy ceiling, DDPS, host | `require_permission` RBAC, `require_human_approval_for_execution=True`, `cap_drop: ALL` | Low |
