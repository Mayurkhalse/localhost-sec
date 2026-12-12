"""
Unit Tests for DDPS Security Invariants Ω1–Ω5 and Automatic Rollback (Tasks C & D).
"""

from backend.app.ddps.policy_stack import DynamicDefensivePolicyStack
from backend.app.schemas.models import DefensiveActionProposal


def test_omega_1_through_5_positive_and_negative():
    baseline = DefensiveActionProposal()

    # Ω1: Auth bypass prevention
    assert DynamicDefensivePolicyStack.validate_omega_1(baseline, {}).passed is True
    r1 = DynamicDefensivePolicyStack.validate_omega_1(baseline, {"auth_service_disabled": True}, attempted_illegal_bypass=True)
    assert r1.passed is False and r1.invariant_code == "OMEGA_1"

    # Ω2: Required auth never disabled under load
    assert DynamicDefensivePolicyStack.validate_omega_2(baseline, {}).passed is True
    r2 = DynamicDefensivePolicyStack.validate_omega_2(baseline, {"bypass_auth_under_load": True})
    assert r2.passed is False and r2.invariant_code == "OMEGA_2"

    # Ω3: ci_runner -> database:5432 blocked when lateral probe active
    r3_fail = DynamicDefensivePolicyStack.validate_omega_3(DefensiveActionProposal(segmentation_mode=0), {"lateral_probe_active": True})
    assert r3_fail.passed is False and r3_fail.invariant_code == "OMEGA_3"
    r3_ok = DynamicDefensivePolicyStack.validate_omega_3(DefensiveActionProposal(segmentation_mode=1), {"lateral_probe_active": True})
    assert r3_ok.passed is True

    # Ω4: Database egress ceiling
    r4_fail = DynamicDefensivePolicyStack.validate_omega_4(DefensiveActionProposal(egress_limit_level=0), {"egress_anomaly_active": True})
    assert r4_fail.passed is False and r4_fail.invariant_code == "OMEGA_4"
    r4_ok = DynamicDefensivePolicyStack.validate_omega_4(DefensiveActionProposal(egress_limit_level=1), {"egress_anomaly_active": True})
    assert r4_ok.passed is True

    # Ω5: Parameter bounds {0, 1, 2}^8
    assert DynamicDefensivePolicyStack.validate_omega_5(baseline).passed is True
    out_of_bounds = DefensiveActionProposal.model_construct(edge_rate_limit_level=5)
    r5 = DynamicDefensivePolicyStack.validate_omega_5(out_of_bounds)
    assert r5.passed is False and r5.invariant_code == "OMEGA_5"


def test_ddps_records_violation_and_blocks_enforcement():
    ddps = DynamicDefensivePolicyStack(cooldown_steps=5)
    res = ddps.validate_action(
        DefensiveActionProposal(segmentation_mode=0, egress_limit_level=0),
        current_step=1,
        current_state={"lateral_probe_active": True, "egress_anomaly_active": True},
    )
    assert res.is_approved is False
    assert ddps.rejected_count == 1
    assert len(ddps.violation_log) == 2
    codes = {v.invariant_code for v in ddps.violation_log}
    assert codes == {"OMEGA_3", "OMEGA_4"}


def test_automatic_rollback_threshold_and_edge_cases():
    ddps = DynamicDefensivePolicyStack(cooldown_steps=1)
    safe_initial = DefensiveActionProposal(edge_rate_limit_level=1)
    ddps.validate_action(safe_initial, current_step=1)

    risky_policy = DefensiveActionProposal(edge_rate_limit_level=2, app_quota_level=2)
    ddps.validate_action(risky_policy, current_step=3)
    assert ddps.current_enforced_policy == risky_policy
    assert ddps.last_known_safe_policy == safe_initial

    # Below threshold (0.79) -> no rollback
    rb_below = ddps.evaluate_and_rollback(0.79, step=4, emit_event=False)
    assert rb_below.triggered is False
    assert ddps.current_enforced_policy == risky_policy

    # At exact threshold (0.80) -> does NOT exceed 80%, no rollback
    rb_at = ddps.evaluate_and_rollback(0.80, step=5, emit_event=False)
    assert rb_at.triggered is False

    # Above threshold (0.81) -> rollback to safe_initial
    rb_above = ddps.evaluate_and_rollback(0.81, step=6, emit_event=False)
    assert rb_above.triggered is True
    assert rb_above.success is True
    assert ddps.current_enforced_policy == safe_initial
    assert "edge_rate_limit_level" in rb_above.affected_actions
    assert ddps.rollback_count == 1

    # Snapshot immutability & repeated rollback safety
    rb_repeat = ddps.evaluate_and_rollback(0.95, step=7, emit_event=False)
    assert rb_repeat.triggered is True
    assert rb_repeat.success is True
    assert ddps.current_enforced_policy == safe_initial

    # Failed rollback when snapshot is missing
    ddps.last_known_safe_policy = None
    rb_fail = ddps.evaluate_and_rollback(0.90, step=8, emit_event=False)
    assert rb_fail.triggered is True
    assert rb_fail.success is False
    assert rb_fail.error is not None


def test_rollback_rejects_invalid_and_non_finite_error_rates():
    ddps = DynamicDefensivePolicyStack(cooldown_steps=0)
    safe_initial = DefensiveActionProposal(edge_rate_limit_level=1, segmentation_mode=1)
    active_policy = DefensiveActionProposal(edge_rate_limit_level=2, segmentation_mode=2)
    ddps.validate_action(safe_initial, current_step=1)
    ddps.validate_action(active_policy, current_step=2)

    invalid_inputs = [None, "0.95", True, float("nan"), float("inf"), float("-inf"), -0.01, 1.01]
    for idx, bad_val in enumerate(invalid_inputs, start=10):
        res = ddps.evaluate_and_rollback(bad_val, step=idx, emit_event=False)
        assert res.triggered is False
        assert res.success is False
        assert res.error is not None
        assert ddps.current_enforced_policy == active_policy
        assert ddps.last_known_safe_policy == safe_initial
        assert ddps.rollback_count == 0
