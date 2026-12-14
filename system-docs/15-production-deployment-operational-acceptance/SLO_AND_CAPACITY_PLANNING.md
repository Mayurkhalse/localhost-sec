# SLO & Capacity Planning

## Measured Load & Concurrency Results (`test_rolling_upgrade_rollback_and_100_client_slo`)

Measured against 2 live Uvicorn instances (`8051`, `8052`) backed by PostgreSQL 16 and Redis 7:

| Concurrency | Requests | Errors | Throughput (req/s) | p50 (ms) | p95 (ms) | p99 (ms) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 25 | 25 | 0 | 267.2 | 55.1 | 65.6 | 71.3 |
| 50 | 50 | 0 | 334.4 | 50.5 | 77.1 | 101.3 |
| 100 | 100 | 0 | 345.9 | 77.4 | 118.1 | 124.0 |

## Initial Operational SLO Targets (Single-Host Profile)

- **API Availability (Readiness):** >= 99.5% during rolling single-instance restarts.
- **Readiness/API p95 Latency:** <= 200ms up to 100 concurrent clients.
- **Error Rate:** 0% under 100-client burst load.
- **PostgreSQL Connection Budget:** `2 API*(6+4) + 2 Worker*(4+2) = 32` max connections (< PostgreSQL default `100`).
