# BastionX — Sprint 05 Unified Platform Architecture

## 1. Cross-Domain Integration Layer
`PlatformOrchestrator` ([orchestrator.py](../../backend/app/platform/orchestrator.py)) and [routes_platform.py](../../backend/app/api/routes_platform.py) provide an application-level orchestration facade without creating circular dependencies or weakening domain boundaries:

```
User / Dashboard (React + TypeScript)
  ↓ JWT + RBAC (routes_auth.py, security.py)
Platform API (/api/v1/platform/*, /api/v1/health/*)
  ├── Domain A: Simulation runs (/api/simulations) -> sync-aegis (source_type="domain_a_simulation")
  ├── Domain B: Isolated Cyber Range (/api/v1/cyber-range/*) -> telemetry (source_type="domain_b_cyber_range")
  ├── AEGIS: DetectionEngine -> CorrelationEngine -> DefenseStateMachine
  ├── Domain C: AISecurityService (provider-independent AIModelProvider)
  ├── DDPS Ω1–Ω5 -> Human Approval -> Trusted Execution -> ApprovalAuditLog
  └── Telemetry & Observability: Redis Pub/Sub + WebSockets + X-Correlation-ID
```

## 2. Observability & Health Endpoints
- `X-Correlation-ID` middleware in [main.py](../../backend/app/main.py) propagates or generates per-request correlation IDs.
- `GET /api/v1/health/live` — Liveness probe.
- `GET /api/v1/health/ready` — Readiness probe verifying PostgreSQL (`SELECT 1`) and Redis status (`200` / `503`).
- `GET /api/v1/health/detailed` — RBAC-protected (`incidents:view`) dependency summary (DB, Redis, Docker, AI provider/circuit state, WebSocket active connection count; zero secrets).
