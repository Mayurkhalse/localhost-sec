"""
Unit Tests for All 8 RL Defense Action Heads in NetworkDefenseEnv (Task A).
"""

import pytest

from backend.app.environments.network_defense_env import NetworkDefenseEnv
from backend.app.topology.network_graph import NetworkTopology


def _advance_to_time(env: NetworkDefenseEnv, target_step: int, action):
    obs = None
    reward = 0.0
    info = {}
    for _ in range(target_step):
        obs, reward, _, _, info = env.step(action)
    return obs, reward, info


def test_all_eight_action_heads_affect_environment_state():
    """Verify every one of the 8 action heads produces measurable state/metric changes."""
    # 1. edge_rate_limit_level (idx 0) under T1499 (t=15s)
    e0 = NetworkDefenseEnv(scenario_name="black_sky", seed=1)
    e1 = NetworkDefenseEnv(scenario_name="black_sky", seed=1)
    e0.reset()
    e1.reset()
    _, _, info0 = _advance_to_time(e0, 20, [0, 0, 0, 0, 0, 0, 0, 0])
    _, _, info1 = _advance_to_time(e1, 20, [1, 0, 0, 0, 0, 0, 0, 0])
    assert info1["metrics"]["effective_availability_pct"] > info0["metrics"]["effective_availability_pct"]

    # 2. connection_limit_level (idx 1) caps edge connection_utilization under T1499
    c0 = NetworkDefenseEnv(scenario_name="black_sky", seed=1)
    c2 = NetworkDefenseEnv(scenario_name="black_sky", seed=1)
    c0.reset()
    c2.reset()
    _advance_to_time(c0, 20, [0, 0, 0, 0, 0, 0, 0, 0])
    _advance_to_time(c2, 20, [0, 1, 0, 0, 0, 0, 0, 0])
    assert c2.topology.get_node(NetworkTopology.EDGE_GW).connection_utilization < c0.topology.get_node(NetworkTopology.EDGE_GW).connection_utilization

    # 3. app_quota_level (idx 2) mitigates T1190 (t=10s)
    aq0 = NetworkDefenseEnv(scenario_name="held_out_evaluation", seed=2)
    aq1 = NetworkDefenseEnv(scenario_name="held_out_evaluation", seed=2)
    aq0.reset()
    aq1.reset()
    _, _, iaq0 = _advance_to_time(aq0, 15, [0, 0, 0, 0, 0, 0, 0, 0])
    _, _, iaq1 = _advance_to_time(aq1, 15, [0, 0, 1, 0, 0, 0, 0, 0])
    assert iaq1["metrics"]["effective_availability_pct"] > iaq0["metrics"]["effective_availability_pct"]

    # 4. auth_throttle_level (idx 3) mitigates T1110 (t=30s)
    au0 = NetworkDefenseEnv(scenario_name="black_sky", seed=3)
    au1 = NetworkDefenseEnv(scenario_name="black_sky", seed=3)
    au0.reset()
    au1.reset()
    _advance_to_time(au0, 35, [1, 0, 0, 0, 0, 0, 0, 0])
    _advance_to_time(au1, 35, [1, 0, 0, 1, 0, 0, 0, 0])
    assert au1.topology.get_node(NetworkTopology.AUTH_SVC).response_latency_ms < au0.topology.get_node(NetworkTopology.AUTH_SVC).response_latency_ms

    # 5. app_concurrency_level (idx 4) reduces application_service CPU under T1190
    ac0 = NetworkDefenseEnv(scenario_name="held_out_evaluation", seed=4)
    ac1 = NetworkDefenseEnv(scenario_name="held_out_evaluation", seed=4)
    ac0.reset()
    ac1.reset()
    _advance_to_time(ac0, 15, [0, 0, 0, 0, 0, 0, 0, 0])
    _advance_to_time(ac1, 15, [0, 0, 0, 0, 1, 0, 0, 0])
    assert ac1.topology.get_node(NetworkTopology.APP_SVC).cpu_utilization < ac0.topology.get_node(NetworkTopology.APP_SVC).cpu_utilization

    # 6. segmentation_mode (idx 5) isolates ci_runner under T1046 (t=60s)
    s0 = NetworkDefenseEnv(scenario_name="black_sky", seed=5)
    s1 = NetworkDefenseEnv(scenario_name="black_sky", seed=5)
    s0.reset()
    s1.reset()
    _advance_to_time(s0, 62, [1, 0, 0, 1, 0, 0, 0, 0])
    _advance_to_time(s1, 62, [1, 0, 0, 1, 0, 1, 0, 0])
    assert s0.topology.get_node(NetworkTopology.DATABASE).is_compromised is True
    assert s1.topology.get_node(NetworkTopology.DATABASE).is_compromised is False

    # 7. egress_limit_level (idx 6) mitigates T1048 (t=35s)
    eg0 = NetworkDefenseEnv(scenario_name="held_out_evaluation", seed=6)
    eg1 = NetworkDefenseEnv(scenario_name="held_out_evaluation", seed=6)
    eg0.reset()
    eg1.reset()
    _, _, ieg0 = _advance_to_time(eg0, 40, [0, 0, 1, 0, 0, 0, 0, 0])
    _, _, ieg1 = _advance_to_time(eg1, 40, [0, 0, 1, 0, 0, 0, 1, 0])
    assert ieg1["metrics"]["effective_availability_pct"] > ieg0["metrics"]["effective_availability_pct"]

    # 8. workload_priority_level (idx 7) shields ci_runner under T1059 (t=45s)
    w0 = NetworkDefenseEnv(scenario_name="black_sky", seed=7)
    w1 = NetworkDefenseEnv(scenario_name="black_sky", seed=7)
    w0.reset()
    w1.reset()
    _advance_to_time(w0, 48, [1, 0, 0, 1, 0, 0, 0, 0])
    _advance_to_time(w1, 48, [1, 0, 0, 1, 0, 0, 0, 1])
    assert w1.topology.get_node(NetworkTopology.CI_RUNNER).cpu_utilization < w0.topology.get_node(NetworkTopology.CI_RUNNER).cpu_utilization


def test_invalid_action_rejection_and_reset_restoration():
    env = NetworkDefenseEnv(scenario_name="black_sky", seed=42)
    env.reset()
    with pytest.raises(AssertionError):
        env.step([1, 2, 3])  # wrong length

    env.step([1, 1, 1, 1, 1, 1, 1, 1])
    assert env.current_step == 1
    obs, info = env.reset()
    assert env.current_step == 0
    assert env.attack_attempts == 0
    assert info["enforced_policy"] == {
        "edge_rate_limit_level": 0,
        "connection_limit_level": 0,
        "app_quota_level": 0,
        "auth_throttle_level": 0,
        "app_concurrency_level": 0,
        "segmentation_mode": 0,
        "egress_limit_level": 0,
        "workload_priority_level": 0,
    }
    assert obs.shape == (14,)
