# Domain B — Container Cyber-Range

**Status:** `PARTIALLY IMPLEMENTED`

## Current Implementation vs. Specification

- **Implemented:**
  - `docker-compose.yml` defines 7 services (`postgres`, `neo4j`, `redis`, `worker-a..d`) on `localhost-net`.
  - `Dockerfile` builds `python:3.10-slim` with CPU-only PyTorch and runs `backend.app.worker_server`.
  - `backend/app/worker_server.py` exposes `/health`, `/reset`, `/step`, `/observation`, `/status` wrapping `NetworkDefenseEnv`.
  - `backend/app/environments/remote_worker_adapter.py` (`RemoteWorkerEnv`) & `docker_manager.py` (`DockerEnvironmentManager`) connect the orchestrator when `use_docker=true`.
- **Planned / Not Yet Implemented:**
  - Real containerized target microservices (Nginx/Envoy with Lua/iptables, FastAPI JWT auth, app workload, Prometheus, Locust attack clients per [context.md](../context.md) §5.2).
  - Human-approved checkpoint deployment gate & Domain A vs. Domain B discrepancy scoring.
  - Frontend `use_docker` toggle (`App.tsx` hardcodes `use_docker: false`) and live `CyberRangeView` polling.

**Related:** [domain-b-cyber-range.mmd](../01-architecture/diagrams/domain-b-cyber-range.mmd), [container-architecture.mmd](../01-architecture/diagrams/container-architecture.mmd)
