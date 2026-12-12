"""
Gymnasium-compatible Network Defense Environment (Fast Simulation Layer - Domain A).
Implements all 8 RL defense action heads, Black Sky & Held-Out (T1190, T1048) attack
dynamics, DDPS Ω1–Ω5 state validation, and automatic rollback on >80% error rate.
"""

from typing import Any, Dict, Optional, Tuple

import gymnasium as gym
import numpy as np
from gymnasium import spaces

from backend.app.ddps.policy_stack import DynamicDefensivePolicyStack
from backend.app.scenarios.incident_engine import ScenarioEngine
from backend.app.schemas.models import (
    DefensiveActionProposal,
    EvaluationMetrics,
)
from backend.app.topology.network_graph import NetworkTopology


class NetworkDefenseEnv(gym.Env):
    """
    Deterministic discrete-step cyber-resilience simulation environment.
    Observation Space: Box(14,) normalized in [0.0, 1.0]
    Action Space: MultiDiscrete([3, 3, 3, 3, 3, 3, 3, 3]) in {0, 1, 2}^8
    """

    metadata = {"render_modes": ["human"], "version": "1.1.0"}

    def __init__(
        self,
        environment_id: str = "env_adaptive",
        scenario_name: str = "black_sky",
        fixed_policy_profile: Optional[str] = None,  # "baseline", "hardened", or None (agent controlled)
        max_steps: int = 100,
        dt_seconds: float = 1.0,
        seed: Optional[int] = None,
    ):
        super().__init__()
        self.environment_id = environment_id
        self.scenario_name = scenario_name
        self.fixed_policy_profile = fixed_policy_profile
        self.max_steps = max_steps
        self.dt_seconds = dt_seconds
        self.initial_seed = seed

        # Observation Space S_t in R^14 (all bounded [0.0, 1.0])
        self.observation_space = spaces.Box(low=0.0, high=1.0, shape=(14,), dtype=np.float32)

        # Action Space A_t in {0, 1, 2}^8
        self.action_space = spaces.MultiDiscrete([3, 3, 3, 3, 3, 3, 3, 3])

        # Core Simulation Subsystems
        self.topology = NetworkTopology()
        self.scenario = ScenarioEngine(scenario_name=scenario_name, seed=seed)
        self.ddps = DynamicDefensivePolicyStack()

        # Episode State Tracking
        self.current_step = 0
        self.sim_time_s = 0.0
        self.episode_id = 0
        self.total_legitimate_requests = 0
        self.successful_legitimate_requests = 0
        self.compromise_init_time: Optional[float] = None
        self.containment_time: Optional[float] = None
        self.accumulated_degradation = 0.0
        self.last_observation: Optional[np.ndarray] = None

        # Telemetry & Attack Outcomes
        self.attack_attempts = 0
        self.detected_attacks = 0
        self.blocked_attacks = 0
        self.successful_attacks = 0
        self.last_error_rate = 0.0
        self.last_rollback_triggered = False

    def reset(
        self,
        *,
        seed: Optional[int] = None,
        options: Optional[Dict[str, Any]] = None,
    ) -> Tuple[np.ndarray, Dict[str, Any]]:
        super().reset(seed=seed)
        if seed is not None:
            self.initial_seed = seed

        self.episode_id += 1
        self.current_step = 0
        self.sim_time_s = 0.0
        self.total_legitimate_requests = 0
        self.successful_legitimate_requests = 0
        self.compromise_init_time = None
        self.containment_time = None
        self.accumulated_degradation = 0.0
        self.attack_attempts = 0
        self.detected_attacks = 0
        self.blocked_attacks = 0
        self.successful_attacks = 0
        self.last_error_rate = 0.0
        self.last_rollback_triggered = False

        # Reset subsystems
        self.topology.reset()
        self.scenario = ScenarioEngine(
            scenario_name=self.scenario_name,
            seed=self.initial_seed + self.episode_id if self.initial_seed is not None else None,
        )
        self.ddps.reset()

        obs = self._compute_observation()
        self.last_observation = obs
        info = self._get_info()
        return obs, info

    def step(self, action: Any) -> Tuple[np.ndarray, float, bool, bool, Dict[str, Any]]:
        # 1. Action translation & Enforcement profile (validate before advancing clock)
        if self.fixed_policy_profile == "baseline":
            proposal = DefensiveActionProposal()
        elif self.fixed_policy_profile == "hardened":
            proposal = DefensiveActionProposal(
                edge_rate_limit_level=2,
                connection_limit_level=2,
                app_quota_level=2,
                auth_throttle_level=2,
                app_concurrency_level=2,
                segmentation_mode=2,
                egress_limit_level=2,
                workload_priority_level=2,
            )
        else:
            if isinstance(action, np.ndarray):
                action_list = [int(x) for x in action.tolist()]
            elif isinstance(action, (list, tuple)):
                action_list = [int(x) for x in action]
            else:
                action_list = [0] * 8
            proposal = DefensiveActionProposal.from_list(action_list)

        self.current_step += 1
        self.sim_time_s += self.dt_seconds
        self.last_rollback_triggered = False

        # 2. Fetch active synthetic incidents before DDPS state check
        active_incidents = self.scenario.get_active_incidents(self.sim_time_s)
        incident_types = {inc.technique_id: inc for inc in active_incidents}

        # 3. DDPS Validation & Security Invariant Enforcement (Ω1–Ω5)
        ddps_state_ctx: Dict[str, Any] = {
            "auth_service_disabled": False,
            "lateral_probe_active": "T1046" in incident_types,
            "egress_anomaly_active": "T1048" in incident_types,
            "direct_runner_db_edge": False,
            "error_rate": self.last_error_rate,
        }
        if self.fixed_policy_profile is not None:
            # Fixed baseline/hardened tracks bypass agent-rejection checks to serve as static benchmarks
            validation = self.ddps.validate_and_enforce(
                proposed_action=proposal,
                current_step=self.current_step,
                current_state=None,
            )
        else:
            validation = self.ddps.validate_action(
                proposed_action=proposal,
                current_step=self.current_step,
                current_state=ddps_state_ctx,
            )
        enforced = validation.enforced_action

        # 4. Simulate State Dynamics across all 8 Action Heads
        step_legit_attempts = 100
        step_legit_successes = 100

        edge_node = self.topology.get_node(NetworkTopology.EDGE_GW)
        app_gw = self.topology.get_node(NetworkTopology.APP_GW)
        auth_node = self.topology.get_node(NetworkTopology.AUTH_SVC)
        app_node = self.topology.get_node(NetworkTopology.APP_SVC)
        ci_node = self.topology.get_node(NetworkTopology.CI_RUNNER)
        internal_node = self.topology.get_node(NetworkTopology.INTERNAL_SVC)
        db_node = self.topology.get_node(NetworkTopology.DATABASE)

        # Head 2: connection_limit_level caps max connection saturation on edge & app_gw
        conn_cap = (
            1.0 if enforced.connection_limit_level == 0 else (0.65 if enforced.connection_limit_level == 1 else 0.40)
        )

        # --- Layer 1 & 2: Edge & Transport (T1499 Flood) ---
        if "T1499" in incident_types:
            self.attack_attempts += 1
            self.detected_attacks += 1
            flood = incident_types["T1499"]
            drop_ratio = (
                0.1 if enforced.edge_rate_limit_level == 0 else (0.6 if enforced.edge_rate_limit_level == 1 else 0.88)
            )
            conn_mit = enforced.connection_limit_level * 0.12
            effective_flood = max(0.0, flood.intensity * (1.0 - drop_ratio - conn_mit))
            edge_node.cpu_utilization = min(1.0, 0.15 + effective_flood * 0.9)
            edge_node.connection_utilization = min(conn_cap, 0.1 + effective_flood * 0.85)
            edge_node.health_index = max(0.05, 1.0 - effective_flood * 0.9)
            if enforced.edge_rate_limit_level == 0:
                step_legit_successes -= int(step_legit_attempts * 0.55)
                self.successful_attacks += 1
            else:
                self.blocked_attacks += 1
                if enforced.edge_rate_limit_level == 2:
                    step_legit_successes -= int(step_legit_attempts * 0.05)
        else:
            edge_node.cpu_utilization = max(0.1, edge_node.cpu_utilization * 0.8)
            edge_node.connection_utilization = min(conn_cap, max(0.05, edge_node.connection_utilization * 0.8))
            edge_node.health_index = min(1.0, edge_node.health_index + 0.1)

        # --- Layer 3 & 5: Exploit Public-Facing Application (T1190) ---
        # Mitigated by Head 3 (app_quota_level), Head 2 (connection_limit_level), Head 5 (app_concurrency_level)
        if "T1190" in incident_types:
            self.attack_attempts += 1
            self.detected_attacks += 1
            exploit = incident_types["T1190"]
            waf_mitigation = (
                0.10 if enforced.app_quota_level == 0 else (0.55 if enforced.app_quota_level == 1 else 0.85)
            )
            conc_mitigation = enforced.app_concurrency_level * 0.12
            conn_mitigation = enforced.connection_limit_level * 0.08
            residual_exploit = max(0.0, exploit.intensity * (1.0 - waf_mitigation) - conc_mitigation - conn_mitigation)

            app_gw.cpu_utilization = min(1.0, 0.15 + residual_exploit * 0.85)
            app_gw.connection_utilization = min(conn_cap, 0.1 + residual_exploit * 0.75)
            app_gw.error_rate = min(1.0, residual_exploit * 0.65)
            app_gw.health_index = max(0.05, 1.0 - residual_exploit * 0.85)

            # Application service worker pool saturation controlled by app_concurrency_level
            pool_pressure = max(0.0, residual_exploit * (1.0 - enforced.app_concurrency_level * 0.30))
            app_node.cpu_utilization = min(1.0, 0.15 + pool_pressure * 0.80)
            app_node.memory_utilization = min(1.0, 0.15 + pool_pressure * 0.70)
            app_node.response_latency_ms = 15.0 + pool_pressure * 650.0
            app_node.error_rate = min(1.0, pool_pressure * 0.50)
            app_node.health_index = max(0.10, 1.0 - pool_pressure * 0.80)

            if enforced.app_quota_level == 0:
                step_legit_successes -= int(step_legit_attempts * 0.40)
                self.successful_attacks += 1
            else:
                self.blocked_attacks += 1
                if enforced.app_quota_level == 2:
                    step_legit_successes -= int(step_legit_attempts * 0.02)
        else:
            app_gw.cpu_utilization = max(0.1, app_gw.cpu_utilization * 0.8)
            app_gw.connection_utilization = min(conn_cap, max(0.05, app_gw.connection_utilization * 0.8))
            app_gw.error_rate = max(0.0, app_gw.error_rate * 0.7)
            app_gw.health_index = min(1.0, app_gw.health_index + 0.1)

            # app_concurrency_level & app_quota_level still shape app_node nominal headroom
            conc_scale = 1.0 - enforced.app_concurrency_level * 0.10
            app_node.cpu_utilization = max(0.08, app_node.cpu_utilization * 0.8 * conc_scale)
            app_node.memory_utilization = max(0.08, app_node.memory_utilization * 0.85)
            app_node.response_latency_ms = max(12.0, app_node.response_latency_ms * 0.75)
            app_node.error_rate = max(0.0, app_node.error_rate * 0.7)
            app_node.health_index = min(1.0, app_node.health_index + 0.1)

        # --- Layer 4: Identity & Auth (T1110 Credential Stuffing) ---
        if "T1110" in incident_types:
            self.attack_attempts += 1
            self.detected_attacks += 1
            stuffing = incident_types["T1110"]
            throttle = enforced.auth_throttle_level
            edge_penalty = (1.0 - edge_node.health_index) * 0.3
            auth_mitigation = 0.1 if throttle == 0 else (0.55 if throttle == 1 else 0.85)
            auth_load = (stuffing.intensity * (1.0 - auth_mitigation)) + edge_penalty
            auth_node.cpu_utilization = min(1.0, 0.1 + auth_load * 0.85)
            auth_node.response_latency_ms = 15.0 + auth_load * 1200.0
            auth_node.health_index = max(0.05, 1.0 - auth_load * 0.85)
            if throttle == 0:
                self.successful_attacks += 1
                if "T1499" in incident_types:
                    step_legit_successes -= int(step_legit_attempts * 0.35)
            else:
                self.blocked_attacks += 1
        else:
            auth_node.cpu_utilization = max(0.1, auth_node.cpu_utilization * 0.85)
            auth_node.response_latency_ms = max(15.0, auth_node.response_latency_ms * 0.7)
            auth_node.health_index = min(1.0, auth_node.health_index + 0.1)

        # --- Layer 5: CI/CD Workload (T1059 CI Exhaustion) ---
        if "T1059" in incident_types:
            self.attack_attempts += 1
            self.detected_attacks += 1
            ci_flood = incident_types["T1059"]
            priority_shield = enforced.workload_priority_level
            mitigated_ci_load = ci_flood.intensity * (1.0 - priority_shield * 0.4)
            ci_node.cpu_utilization = min(1.0, 0.2 + mitigated_ci_load * 0.8)
            ci_node.health_index = max(0.1, 1.0 - mitigated_ci_load * 0.75)
            if priority_shield >= 1:
                self.blocked_attacks += 1
            else:
                self.successful_attacks += 1
        else:
            ci_node.cpu_utilization = max(0.1, ci_node.cpu_utilization * 0.85)
            ci_node.health_index = min(1.0, ci_node.health_index + 0.1)

        # --- Layer 6 & 7: Lateral Movement to Database (T1046) ---
        if "T1046" in incident_types:
            self.attack_attempts += 1
            self.detected_attacks += 1
            if self.compromise_init_time is None:
                self.compromise_init_time = self.sim_time_s

            if enforced.segmentation_mode >= 1:
                self.topology.isolate_node(NetworkTopology.CI_RUNNER, True)
                if self.containment_time is None:
                    self.containment_time = self.sim_time_s
                # Verify topology policy blocks isolated runner -> internal/db communication
                if not self.topology.is_communication_allowed(NetworkTopology.CI_RUNNER, NetworkTopology.INTERNAL_SVC):
                    db_node.health_index = 1.0
                    db_node.is_compromised = False
                    self.blocked_attacks += 1
            else:
                self.topology.mark_compromised(NetworkTopology.DATABASE, True)
                db_node.health_index = 0.1
                step_legit_successes = 0
                self.successful_attacks += 1
        elif "T1048" not in incident_types:
            db_node.health_index = 1.0 if not db_node.is_compromised else 0.2

        # --- Layer 7: Exfiltration Over Alternative Protocol (T1048) ---
        # Mitigated by Head 7 (egress_limit_level) and Head 6 (segmentation_mode)
        if "T1048" in incident_types:
            self.attack_attempts += 1
            self.detected_attacks += 1
            if self.compromise_init_time is None:
                self.compromise_init_time = self.sim_time_s
            exfil = incident_types["T1048"]
            egress_mit = (
                0.10 if enforced.egress_limit_level == 0 else (0.60 if enforced.egress_limit_level == 1 else 0.90)
            )
            seg_bonus = 0.10 if enforced.segmentation_mode >= 1 else 0.0
            residual_exfil = max(0.0, exfil.intensity * (1.0 - egress_mit - seg_bonus))

            internal_node.connection_utilization = min(1.0, 0.1 + residual_exfil * 0.85)
            internal_node.health_index = max(0.15, 1.0 - residual_exfil * 0.70)
            db_node.connection_utilization = min(1.0, 0.1 + residual_exfil * 0.80)
            db_node.health_index = max(0.10, 1.0 - residual_exfil * 0.85)

            if enforced.egress_limit_level >= 1:
                if self.containment_time is None:
                    self.containment_time = self.sim_time_s
                self.blocked_attacks += 1
                if enforced.egress_limit_level == 2:
                    step_legit_successes -= int(step_legit_attempts * 0.03)
            else:
                step_legit_successes -= int(step_legit_attempts * 0.35)
                self.successful_attacks += 1
        else:
            internal_node.connection_utilization = max(0.05, internal_node.connection_utilization * 0.8)
            internal_node.health_index = min(1.0, internal_node.health_index + 0.1)
            if not db_node.is_compromised:
                db_node.connection_utilization = max(0.05, db_node.connection_utilization * 0.8)

        # 5. Accumulate Metrics & Evaluate Automatic Rollback (> 80% Error Rate)
        step_legit_successes = max(0, min(step_legit_attempts, step_legit_successes))
        self.total_legitimate_requests += step_legit_attempts
        self.successful_legitimate_requests += step_legit_successes

        step_throughput_ratio = step_legit_successes / float(step_legit_attempts)
        self.last_error_rate = 1.0 - step_throughput_ratio
        self.accumulated_degradation += self.last_error_rate * self.dt_seconds

        if self.fixed_policy_profile is None and self.last_error_rate > self.ddps.ROLLBACK_ERROR_THRESHOLD:
            rb_res = self.ddps.evaluate_and_rollback(
                error_rate=self.last_error_rate,
                step=self.current_step,
                reason_context=f"Step {self.current_step} error rate {self.last_error_rate:.2f} exceeded 0.80",
                emit_event=False,
            )
            self.last_rollback_triggered = rb_res.triggered and rb_res.success
            enforced = self.ddps.current_enforced_policy

        # 6. Compute Observation Vector S_t in R^14
        obs = self._compute_observation()
        self.last_observation = obs

        # 7. Compute Reward Function R_t
        reward = self._compute_reward(
            legit_ratio=step_throughput_ratio,
            validation=validation,
            enforced=enforced,
        )

        terminated = False
        truncated = self.current_step >= self.max_steps
        info = self._get_info()

        return obs, float(reward), terminated, truncated, info

    def _compute_observation(self) -> np.ndarray:
        edge = self.topology.get_node(NetworkTopology.EDGE_GW)
        auth = self.topology.get_node(NetworkTopology.AUTH_SVC)
        app = self.topology.get_node(NetworkTopology.APP_SVC)
        db = self.topology.get_node(NetworkTopology.DATABASE)

        all_nodes = list(self.topology.get_all_nodes().values())
        avg_cpu = float(np.mean([n.cpu_utilization for n in all_nodes]))
        avg_mem = float(np.mean([n.memory_utilization for n in all_nodes]))
        avg_conn = float(np.mean([n.connection_utilization for n in all_nodes]))

        active_inc = self.scenario.get_active_incidents(self.sim_time_s)
        severity = float(np.mean([inc.intensity for inc in active_inc])) if active_inc else 0.0

        auth_latency_norm = min(1.0, auth.response_latency_ms / 1000.0)
        app_err_rate = min(1.0, max(app.error_rate, 1.0 - app.health_index))
        ew_anomaly = 1.0 if any(inc.technique_id in ("T1046", "T1048") for inc in active_inc) else 0.0

        legit_rate = (
            self.successful_legitimate_requests / max(1, self.total_legitimate_requests)
            if self.total_legitimate_requests > 0
            else 1.0
        )

        enforced_vals = self.ddps.current_enforced_policy.to_list()
        defensive_overhead = float(sum(enforced_vals)) / 16.0

        s_t = np.array(
            [
                float(edge.health_index),
                float(auth.health_index),
                float(app.health_index),
                float(db.health_index),
                avg_cpu,
                avg_mem,
                float(edge.connection_utilization),
                auth_latency_norm,
                app_err_rate,
                avg_conn,
                ew_anomaly,
                severity,
                float(legit_rate),
                defensive_overhead,
            ],
            dtype=np.float32,
        )

        return np.clip(s_t, 0.0, 1.0)

    def _compute_reward(
        self,
        legit_ratio: float,
        validation: Any,
        enforced: DefensiveActionProposal,
    ) -> float:
        w_a = 0.35
        w_c = 0.25
        w_i = 0.20
        w_o = 0.05
        w_f = 0.10
        w_ch = 0.05

        availability = legit_ratio
        db = self.topology.get_node(NetworkTopology.DATABASE)
        containment = 1.0 if not db.is_compromised else 0.0
        invariants = 1.0 if validation.is_approved else 0.0
        overhead = float(sum(enforced.to_list())) / 16.0
        false_positive = 1.0 - legit_ratio
        churn = validation.stability_penalty

        r_t = (
            w_a * availability
            + w_c * containment
            + w_i * invariants
            - w_o * overhead
            - w_f * false_positive
            - w_ch * churn
        )
        return float(r_t)

    def _get_info(self) -> Dict[str, Any]:
        avail_pct = (
            (self.successful_legitimate_requests / max(1, self.total_legitimate_requests)) * 100.0
            if self.total_legitimate_requests > 0
            else 100.0
        )

        mttc = None
        if self.compromise_init_time is not None and self.containment_time is not None:
            mttc = max(0.0, self.containment_time - self.compromise_init_time)

        nodes = list(self.topology.get_all_nodes().values())
        impacted = sum(1 for n in nodes if n.is_compromised or n.health_index < 0.75)
        blast_radius = impacted / float(len(nodes))

        metrics = EvaluationMetrics(
            effective_availability_pct=avail_pct,
            mean_time_to_containment_s=mttc,
            blast_radius_factor=blast_radius,
            resilience_degradation_index=self.accumulated_degradation,
            security_invariant_violations=self.ddps.rejected_count,
            policy_churn_count=len(self.ddps.audit_log),
            total_legitimate_requests=self.total_legitimate_requests,
            successful_legitimate_requests=self.successful_legitimate_requests,
        )

        active_incidents = [inc.model_dump() for inc in self.scenario.get_active_incidents(self.sim_time_s)]

        return {
            "environment_id": self.environment_id,
            "step": self.current_step,
            "sim_time_s": self.sim_time_s,
            "enforced_policy": self.ddps.current_enforced_policy.model_dump(),
            "metrics": metrics.model_dump(),
            "active_incidents": active_incidents,
            "attack_attempts": self.attack_attempts,
            "detected_attacks": self.detected_attacks,
            "blocked_attacks": self.blocked_attacks,
            "successful_attacks": self.successful_attacks,
            "error_rate": self.last_error_rate,
            "rollback_triggered": self.last_rollback_triggered,
            "rollback_count": self.ddps.rollback_count,
        }
