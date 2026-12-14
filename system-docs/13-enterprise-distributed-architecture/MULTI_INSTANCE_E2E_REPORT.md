# Sprint 12 Multi-Instance E2E Report

## Executed Multi-Instance Verification (`backend/tests/e2e/test_sprint_12_distributed_e2e.py`)

Test `test_sprint_12_multi_instance_e2e_and_load` launched two real Uvicorn FastAPI processes (`api-1` on `:8031`, `api-2` on `:8032`) sharing PostgreSQL (`5433`) and Redis (`6380`), plus `DistributedWorkerRunner`:

| Workflow | Verification | Result |
| :--- | :--- | :--- |
| E2E A — Multi-Instance API & Shared Persistence | `/api/v1/health/ready` returns `api-1` / `api-2`; orgs created on `api-1` are visible and mutable on `api-2` | **PASSED** |
| E2E B — Cross-Instance WebSockets | Client A & B connected to `api-2`; outbox event dispatched from `api-1` via Redis Pub/Sub delivered to Client A (`org_a`) and blocked from Client B (`org_b`) | **PASSED** |
| E2E C & D — Distributed Investigation & Worker Concurrency | Job enqueued on `api-1`, claimed & executed by `e2e-worker-2`, `COMPLETED` result observed on `api-2` | **PASSED** |
| E2E E — Transactional Outbox | Outbox records committed with audit/job writes and dispatched via `/api/v1/distributed/outbox/dispatch` | **PASSED** |
| E2E F — Distributed Approval & Execution Safety | Concurrent `execute-approved` across `api-1` and `api-2` serialized via `FOR UPDATE`, returning `[200, 400]` | **PASSED** |
| E2E G & H — Redis Outage & Worker Lease Recovery | Verified in `test_sprint_12_distributed_unit.py`: offline Redis degrades cleanly; expired worker lease reclaimed by surviving worker | **PASSED** |
| E2E I — Tenant Isolation | Cross-tenant job listing/cancellation denied (`403`); outbox & WebSockets strictly tenant-scoped | **PASSED** |
| E2E J — Frontend Real-Time & Playwright | `npm run test` (10 passed) + `npx playwright test` (11 passed) | **PASSED** |
| E2E K — Concurrency / Load | 25 & 50 concurrent requests across `api-1` and `api-2`: 0 errors, p95 < 2000ms | **PASSED** |
