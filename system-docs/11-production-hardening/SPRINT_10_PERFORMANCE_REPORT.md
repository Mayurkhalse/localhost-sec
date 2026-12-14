# Sprint 10 — API & Frontend Performance Report

## 1. Backend API Latency & Throughput (`s10_benchmark.py`, 20 iterations/endpoint, 0.0% error rate)

| Endpoint | p50 (ms) | p95 (ms) | p99 (ms) | Throughput (req/s) |
|---|---|---|---|---|
| `GET /api/v1/health/live` | 2.92 | 78.68 | 78.68 | 148.1 |
| `GET /api/v1/health/ready` | 4.43 | 5.53 | 5.53 | 220.9 |
| `GET /api/simulations` | 6.16 | 11.38 | 11.38 | 155.1 |
| `GET /api/v1/observability/metrics` | 7.93 | 9.63 | 9.63 | 124.1 |
| `GET /api/v1/enterprise/audit` | 9.35 | 12.29 | 12.29 | 102.3 |
| `GET /api/v1/aegis/detections` | 9.58 | 16.16 | 16.16 | 98.2 |
| `GET /api/v1/aegis/incidents` | 10.13 | 13.61 | 13.61 | 97.3 |
| `GET /api/v1/enterprise/orgs` | 10.18 | 13.35 | 13.35 | 96.4 |
| `GET /api/v1/hunting/hunts` | 10.90 | 14.14 | 14.14 | 90.9 |
| `GET /api/v1/investigations` | 11.65 | 21.97 | 21.97 | 80.3 |
| `GET /api/v1/approvals/pending` | 30.41 | 194.58 | 194.58 | 23.8 |
| `GET /api/v1/platform/overview` | 139.83 | 300.45 | 300.45 | 5.7 |
| `GET /api/v1/health/detailed` | 305.71 | 724.87 | 724.87 | 3.0 |

- **DB Pool Snapshot Post-Load:** `size=10`, `checkedout=1`, `checkedin=7`, `0` pool exhaustion errors.

## 2. Frontend Production Bundle (`npm run build`)
- `dist/assets/index-XjSwZU-y.js`: `333.83 kB` (`87.35 kB` gzip)
- `dist/assets/index-CHlwxShV.css`: `29.75 kB` (`5.64 kB` gzip)
- Unauthenticated initial load fires `0` failing requests (`401`/`404` eliminated in Sprints 09.1–09.2).
