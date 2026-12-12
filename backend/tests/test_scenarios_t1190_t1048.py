"""
Tests for Held-Out MITRE ATT&CK Scenarios T1190 and T1048 (Task B).
"""

import json
from pathlib import Path

from backend.app.environments.network_defense_env import NetworkDefenseEnv
from backend.app.scenarios.incident_engine import ScenarioEngine
from backend.app.topology.network_graph import NetworkTopology


def test_t1190_and_t1048_event_generation_and_reproducibility():
    s1 = ScenarioEngine("held_out_evaluation", seed=99)
    s2 = ScenarioEngine("held_out_evaluation", seed=99)
    assert len(s1.events) == 2
    assert s1.events[0].technique_id == "T1190"
    assert s1.events[1].technique_id == "T1048"
    assert s1.events[0].intensity == s2.events[0].intensity
    assert s1.events[1].intensity == s2.events[1].intensity


def test_t1190_and_t1048_defense_interaction_and_outcomes():
    unprotected = NetworkDefenseEnv(scenario_name="held_out_evaluation", fixed_policy_profile="baseline", seed=123)
    defended = NetworkDefenseEnv(scenario_name="held_out_evaluation", seed=123)
    unprotected.reset()
    defended.reset()

    for step in range(1, 50):
        unprotected.step([0] * 8)
        # Apply WAF quota, app concurrency, and egress limit
        _, _, _, _, inf_def = defended.step([0, 1, 1, 0, 1, 1, 1, 0])

    inf_unp = unprotected._get_info()
    assert inf_unp["attack_attempts"] > 0
    assert inf_unp["successful_attacks"] > 0
    assert inf_def["blocked_attacks"] > 0
    assert inf_def["metrics"]["effective_availability_pct"] > inf_unp["metrics"]["effective_availability_pct"]
    assert defended.topology.get_node(NetworkTopology.APP_GW).health_index > unprotected.topology.get_node(NetworkTopology.APP_GW).health_index
    assert defended.topology.get_node(NetworkTopology.DATABASE).health_index > unprotected.topology.get_node(NetworkTopology.DATABASE).health_index


def test_aegis_mapping_reflects_t1190_and_t1048():
    mapping_path = Path("backend/mitre/aegis-mapping.json")
    data = json.loads(mapping_path.read_text(encoding="utf-8"))
    assert data["T1190"]["implementation_status"] == "scenario_implemented"
    assert data["T1048"]["implementation_status"] == "scenario_implemented"
