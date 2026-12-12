# Known Limitations & Technical Debt

1. **RL Action & Scenario Gaps:** 4 of 8 action heads (`connection_limit_level`, `app_quota_level`, `app_concurrency_level`, `egress_limit_level`) and `T1190`/`T1048` have no effect in `NetworkDefenseEnv.step()`.
2. **DDPS Invariants Not Triggered in Simulation:** `attempted_illegal_bypass` is never passed in `NetworkDefenseEnv.step()`.
3. **Hardcoded `run_m1_demo.py`:** Overrides `env_b_adaptive` actions instead of evaluating a trained PPO policy.
4. **ID Mismatches:** `seed.py` uses `ENV-A..D` and `auth_svc` vs. `vector_manager.py` (`env_a_baseline..`) and `NetworkTopology` (`auth_service`).
5. **Unused DB Tables:** 10 operational ORM tables in `backend/db/models.py` are never written at runtime; `User`/`Role`/`UserRole` have no auth endpoints.
6. **Silent DB Fallbacks:** `postgres.py` and `neo4j_ephemeral.py` silently fall back to `:memory:` SQLite / dict graphs.
7. **Static Frontend Sub-Views:** `SimulationsView`, `CyberRangeView`, `InstanceDetailModal`, and Env C/D MTTC/RDI in `BenchmarkTable` use static data.
8. **Duplicate Documentation File:** `documentation/FRONTEND_INTEGRATION.md` is an exact duplicate of `system-docs/FRONTEND_INTEGRATION.md` (preserved per safety rules; `system-docs/FRONTEND_INTEGRATION.md` is canonical).
9. **Pre-Existing Ruff Backlog:** Untouched legacy files in `backend/` contain ~80 unused imports / trailing blank-line whitespace (`W293`).
