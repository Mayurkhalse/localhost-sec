# Sustained Load & Chaos Test Results

---

## 1. Test Specification

- **Test:** `backend/tests/production/test_sprint_15_ops_and_pitr.py::test_sustained_mixed_load_and_chaos_resilience`
- **Topology:** Two live Uvicorn API instances (`chaos-1` on `127.0.0.1:8061`, `chaos-2` on `127.0.0.1:8062`) sharing PostgreSQL and Redis.
- **Workload:** 100 concurrent mixed authenticated requests across `/api/v1/health/ready`, `/api/v1/distributed/metrics`, `/api/v1/ops/incidents`, and `/metrics` using `ThreadPoolExecutor(max_workers=25)`.
- **Chaos Injection:** `p2.terminate()` (`chaos-2` killed mid-run), followed by readiness verification on `chaos-1`.

---

## 2. Observed Results

- **Requests:** `100`
- **Errors (`status != 200`):** `0`
- **Throughput:** `130.5 req/s`
- **Latency:** `p50 = 121.0ms`, `p95 = 409.7ms`, `p99 = 624.0ms`
- **Failover:** `chaos-1` (`/api/v1/health/ready`) returned `HTTP 200` immediately after `chaos-2` termination.
- **Verdict:** **PASSED**
