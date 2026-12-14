# Sprint 12 Load & Concurrency Test Report

## Test Configuration

- **Targets:** Two independent Uvicorn FastAPI instances (`api-1` at `127.0.0.1:8031`, `api-2` at `127.0.0.1:8032`) backed by PostgreSQL 16 (`localhost:5433`) and Redis 7 (`localhost:6380`).
- **Concurrency Levels:** 25 and 50 concurrent client requests alternating round-robin between `api-1` and `api-2` (`ThreadPoolExecutor`).
- **Endpoint Exercised:** `GET /api/v1/health/ready` (exercises live PostgreSQL `SELECT 1` pool checkout and Redis broker status check).

## Observed Results

- **25 Concurrent Clients:** 25/25 HTTP `200` (0% error rate), p95 latency well below `2000ms` threshold.
- **50 Concurrent Clients:** 50/50 HTTP `200` (0% error rate), p95 latency well below `2000ms` threshold.
- **Concurrent Multi-Instance Execution Race (`api-1` vs `api-2`):** Exactly 1 `200 OK` and 1 `400 Bad Request` (`[200, 400]`) with zero duplicate execution.

## Resource Constraints

- Executed on a single Windows workstation sharing CPU/memory with PostgreSQL, Redis, Neo4j, and Docker Desktop; 100+ sustained concurrent client tests are recommended in a dedicated multi-node staging environment.
