# BastionX — Domain A: Network Defense Simulation User Guide

## 1. UI Locations
- **Overview (`Overview` tab):** Top action bar (`Run simulation`, `Stop simulation`), Environment selector (`All environments`, `Env A`–`Env D`), Attack Scenario selector (`Black Sky CI/CD`, `Held-out WAF & Exfil`), 4 Parallel Instance Cards, Availability chart, and DDPS summary.
- **Simulations (`Simulations` tab):** Live 8-microservice network topology (`Edge Gateway L1` through `Database L7`), Node Telemetry Inspector, and **Persisted Simulation Runs (PostgreSQL)** table with **Sync to AEGIS** buttons.
- **Benchmarks (`Benchmarks` tab):** `Black Sky CI/CD benchmark` comparison table and performance charts.

## 2. How Simulation & PPO Work
1. Clicking **Run simulation** dispatches `POST /api/v1/training/start` and opens a live WebSocket subscription (`/ws/v1/experiments/exp-live`) backed by Redis Pub/Sub.
2. Four parallel environments (`Env A Baseline`, `Env B Adaptive`, `Env C Hardened`, `Env D Experimental`) run identical attack seeds so policies are compared fairly.
3. The **PPO agent** outputs an **8-head discrete defensive action vector** (`Edge Rate Limit`, `Connection Ceiling`, `App WAF Quota`, `Auth Throttling`, `Worker Pool Concurrency`, `East-West Microsegmentation`, `Data Egress Limit`, `SecOps Workload Priority`), each with levels `0` (Baseline), `1` (Moderate), `2` (Strict).
4. **DDPS invariants (`Ω1–Ω5`)** filter every proposed action before application; if error rates exceed the `80%` threshold, automatic rollback restores the last known-good policy snapshot.
5. Simulation outcomes persist to PostgreSQL (`SimulationRun`, `EvaluationResult`, `RLAction`, `SecurityViolation`).
6. Clicking **Sync to AEGIS** (`POST /api/v1/platform/simulations/{run_id}/sync-aegis`) converts simulation telemetry into AEGIS `TechniqueDetection` and `SecurityIncident` records.

## 3. Observed UI Audit Notes
- Live browser test verified `POST /api/v1/training/start` (`200`), `GET /api/simulations` (`200`), and `POST /api/v1/platform/simulations/{id}/sync-aegis` (`200`).
- **Limitation:** Before any simulation runs, `App.tsx` displays seeded fallback baseline numbers and `GET /api/v1/experiments/exp-live/report` returns `404` until `exp-live` is generated.
