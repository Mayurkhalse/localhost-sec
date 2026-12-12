"""
E2E Workflow C: Defense Response & DDPS Enforcement.
Verifies security event -> defense proposal -> DDPS Ω1–Ω5 validation -> enforcement ->
automatic rollback on >80% error rate -> audit & violation logging.
"""

import pytest

from backend.app.ddps.policy_stack import DynamicDefensivePolicyStack
from backend.app.environments.network_defense_env import NetworkDefenseEnv
from backend.app.schemas.models import DefensiveActionProposal


@pytest.mark.e2e
def test_defense_enforcement_and_rollback_workflow_e2e():
    env = NetworkDefenseEnv(environment_id="env_b_adaptive", scenario_name="black_sky", max_steps=100, seed=42)
    env.reset(seed=42)

    # 1. Valid moderate policy passes DDPS
    _, _, _, _, info1 = env.step([1, 1, 1, 1, 1, 1, 1, 1])
    assert info1["enforced_policy"]["segmentation_mode"] == 1

    # 2. Advance to step 60 where lateral probing triggers Ω3 if segmentation_mode == 0
    for _ in range(58):
        env.step([1, 1, 1, 1, 1, 1, 1, 1])

    _, _, _, _, info_viol = env.step([1, 1, 1, 1, 1, 0, 1, 1])
    assert env.ddps.rejected_count >= 1
    assert any(v.invariant_code == "OMEGA_3" for v in env.ddps.violation_log)
    # Rejected action must not mutate enforced segmentation_mode
    assert info_viol["enforced_policy"]["segmentation_mode"] == 1

    # 3. Direct rollback threshold verification (>0.80)
    ddps = DynamicDefensivePolicyStack(cooldown_steps=0)
    safe = DefensiveActionProposal(edge_rate_limit_level=1, segmentation_mode=1)
    risky = DefensiveActionProposal(edge_rate_limit_level=2, segmentation_mode=2)
    ddps.validate_action(safe, current_step=1)
    ddps.validate_action(risky, current_step=2)

    rb = ddps.evaluate_and_rollback(0.85, step=3, emit_event=False)
    assert rb.triggered is True
    assert rb.success is True
    assert ddps.current_enforced_policy == safe
