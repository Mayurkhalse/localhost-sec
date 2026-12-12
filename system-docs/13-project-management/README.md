# Project Management & Roadmap

- [FEATURE_STATUS.md](FEATURE_STATUS.md) — Current implementation status summary across all subsystems.
- [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md) — Verified architectural gaps and technical debt.

## Roadmap
- **Sprint 01 (`COMPLETED`):** Redis Pub/Sub + per-client WS queues, `CentralTrainingService` state machine & cleanup, `MetricsAggregationService`, `SimulationLifecycleManager`, 43 backend + 7 frontend tests, GitHub Actions CI.
- **Sprint 02 (`PLANNED`):** Wire remaining 4/8 RL action heads & `T1190`/`T1048` in `NetworkDefenseEnv`, enforce DDPS $\Omega_1$–$\Omega_5$ & auto-rollback in `step()`, unify `seed.py` vs. `NetworkTopology` IDs, and wire frontend static sub-views (`SimulationsView`, `CyberRangeView`, `InstanceDetailModal`).
- **Sprint 03+ (`PLANNED`):** Domain C real Gemini/Gemma API integration, AEGIS detection/correlation/plugin engine, Auth/RBAC, and Domain B real containerized target services.
