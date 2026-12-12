# Domain A — Network Defense Simulation, RL & DDPS

**Status:** `PARTIALLY IMPLEMENTED`

## Components

| Component | Source | Status | Notes |
|---|---|---|---|
| `NetworkDefenseEnv` | `backend/app/environments/network_defense_env.py` | `PARTIALLY IMPLEMENTED` | 14-dim obs, 8-action space. Only 4/8 action heads (`edge_rate_limit_level`, `auth_throttle_level`, `workload_priority_level`, `segmentation_mode`) affect state; `connection_limit_level`, `app_quota_level`, `app_concurrency_level`, `egress_limit_level` are no-ops. `held_out_evaluation` (`T1190`, `T1048`) has no handlers in `step()`. |
| `ParallelEnvironmentManager` | `backend/app/environments/vector_manager.py` | `IMPLEMENTED` | Synchronously steps `env_a_baseline` (`[0]*8`), `env_b_adaptive`, `env_c_hardened` (`[2]*8`), `env_d_experimental`. |
| `NetworkTopology` | `backend/app/topology/network_graph.py` | `IMPLEMENTED` | 8 canonical nodes + allowlist edges. `is_communication_allowed()` is not called during `step()`. |
| `ScenarioEngine` | `backend/app/scenarios/incident_engine.py` | `IMPLEMENTED` | Hardcoded `black_sky`, `held_out_evaluation`, `quiescent`. Disconnected from Postgres `attack_scenarios`. |
| `PPOAgent` | `backend/app/rl/ppo_agent.py` | `IMPLEMENTED` | PyTorch `14→64→64→8×3` Actor-Critic with GAE & clipped loss. `update()` lacks a dedicated unit test. |
| `DynamicDefensivePolicyStack` | `backend/app/ddps/policy_stack.py` | `PARTIALLY IMPLEMENTED` | Cooldown & bounds checks work; `attempted_illegal_bypass` is never passed in `step()`, and $\Omega_1$–$\Omega_5$ / >80% auto-rollback are not wired. |

**Related:** [domain-a-execution.mmd](../01-architecture/diagrams/domain-a-execution.mmd), [ddps-enforcement.mmd](../01-architecture/diagrams/ddps-enforcement.mmd), [context.md](../context.md)
