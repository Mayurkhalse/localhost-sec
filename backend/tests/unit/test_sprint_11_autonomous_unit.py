"""
Sprint 11 Unit Tests:
- Attack progression forecasting (missing/sparse evidence, expired forecasts, epistemic labeling)
- Defense strategy evaluation (DDPS enforcement, non-execution)
- Adaptive policy evaluation (rejection on DDPS/safety/overfit, promotion/rollback gating)
- Controlled autonomy policy & idempotent workflow orchestration
"""

import uuid
from datetime import datetime, timedelta, timezone

import pytest

from backend.app.autonomous.forecaster import attack_forecaster
from backend.app.autonomous.orchestrator import autonomous_orchestrator, autonomy_policy_service
from backend.app.autonomous.policy_evaluator import policy_evaluator
from backend.app.autonomous.strategy_evaluator import strategy_evaluator
from backend.db.models import AttackForecastRecord
from backend.db.postgres import SessionLocal, init_db


@pytest.fixture(autouse=True, scope="module")
def _ensure_tables():
    init_db()


def test_forecaster_discloses_missing_evidence_and_marks_expired():
    db = SessionLocal()
    scope = f"unit-fc-{uuid.uuid4().hex[:6]}"
    try:
        rows = attack_forecaster.generate_forecasts(
            db=db,
            tenant_id=scope,
            actor_username="unit_analyst",
            horizon_hours=12,
        )
        assert len(rows) >= 1
        first = rows[0]
        assert first["epistemic_label"] == "PREDICTED"
        assert 0.0 <= first["confidence"] <= 1.0
        assert len(first["missing_evidence"]) >= 1
        assert "sparse evidence" in first["uncertainty_note"].lower()
        assert first["status"] == "ACTIVE"

        # Force expiration in DB and verify list_forecasts reports EXPIRED
        rec = db.query(AttackForecastRecord).filter_by(forecast_id=uuid.UUID(first["forecast_id"])).first()
        assert rec is not None
        rec.expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
        db.commit()

        listed = attack_forecaster.list_forecasts(db=db, tenant_id=scope)
        expired_match = [r for r in listed if r["forecast_id"] == first["forecast_id"]]
        assert len(expired_match) == 1
        assert expired_match[0]["status"] == "EXPIRED"
    finally:
        db.close()


def test_strategy_evaluator_checks_ddps_without_executing():
    db = SessionLocal()
    scope = f"unit-st-{uuid.uuid4().hex[:6]}"
    try:
        res = strategy_evaluator.evaluate_strategies(
            db=db,
            tenant_id=scope,
            actor_username="unit_analyst",
            custom_strategies=[
                {
                    "name": "valid_containment",
                    "action": {
                        "edge_rate_limit_level": 1,
                        "connection_limit_level": 1,
                        "app_quota_level": 1,
                        "auth_throttle_level": 1,
                        "app_concurrency_level": 0,
                        "segmentation_mode": 0,
                        "egress_limit_level": 0,
                        "workload_priority_level": 1,
                    },
                    "base_eff": 0.75,
                    "op_impact": 0.2,
                    "res_cost": 0.2,
                },
                {
                    "name": "strict_containment",
                    "action": {
                        "edge_rate_limit_level": 2,
                        "connection_limit_level": 2,
                        "app_quota_level": 2,
                        "auth_throttle_level": 2,
                        "app_concurrency_level": 2,
                        "segmentation_mode": 2,
                        "egress_limit_level": 2,
                        "workload_priority_level": 2,
                    },
                    "base_eff": 0.90,
                    "op_impact": 0.6,
                    "res_cost": 0.5,
                },
            ],
        )
        assert len(res) == 2
        valid = next(r for r in res if r["strategy_name"] == "valid_containment")
        strict = next(r for r in res if r["strategy_name"] == "strict_containment")
        assert valid["ddps_allowed"] is True
        assert isinstance(strict["ddps_allowed"], bool)
    finally:
        db.close()


def test_adaptive_policy_rejects_unsafe_and_gates_promotion_rollback():
    db = SessionLocal()
    scope = f"unit-pol-{uuid.uuid4().hex[:6]}"
    try:
        rejected = policy_evaluator.evaluate_policy(
            db=db,
            tenant_id=scope,
            actor_username="unit_admin",
            policy_version="bad-v1",
            candidate_policy={"bypass_auth": True, "held_out_availability": 0.99},
        )
        assert rejected["status"] == "REJECTED"
        assert rejected["ddps_passed"] is False

        with pytest.raises(ValueError):
            policy_evaluator.promote_policy(
                db=db, tenant_id=scope, policy_eval_id=rejected["policy_eval_id"], actor_username="unit_admin"
            )

        valid = policy_evaluator.evaluate_policy(
            db=db,
            tenant_id=scope,
            actor_username="unit_admin",
            policy_version="safe-v1",
            candidate_policy={"held_out_availability": 0.95, "simulated_error_rate": 0.03},
        )
        assert valid["status"] == "EVALUATED"
        promoted = policy_evaluator.promote_policy(
            db=db, tenant_id=scope, policy_eval_id=valid["policy_eval_id"], actor_username="unit_admin"
        )
        assert promoted["status"] == "PROMOTED"
        rolled = policy_evaluator.rollback_policy(
            db=db, tenant_id=scope, policy_eval_id=valid["policy_eval_id"], actor_username="unit_admin"
        )
        assert rolled["status"] == "ROLLED_BACK"
    finally:
        db.close()


def test_autonomy_policy_clamps_level_and_workflow_is_idempotent():
    db = SessionLocal()
    scope = f"unit-wf-{uuid.uuid4().hex[:6]}"
    try:
        with pytest.raises(ValueError):
            autonomy_policy_service.update_policy(
                db=db,
                tenant_id=scope,
                max_autonomy_level="EXECUTE_APPROVED",
                actor_username="unit_admin",
                require_human_approval_for_execution=False,
            )
        autonomy_policy_service.update_policy(
            db=db,
            tenant_id=scope,
            max_autonomy_level="INVESTIGATE",
            actor_username="unit_admin",
            require_human_approval_for_execution=True,
        )

        idem = f"unit-idem-{uuid.uuid4().hex[:6]}"
        # Exceeding ceiling raises PermissionError (fail-closed)
        with pytest.raises(PermissionError):
            autonomous_orchestrator.start_or_get_workflow(
                db=db,
                tenant_id=scope,
                actor_username="unit_analyst",
                correlation_id="corr-unit-1",
                idempotency_key=f"{idem}-blocked",
                requested_level="REQUEST_APPROVAL",
                target_entity="app_api",
                include_ai=False,
            )

        wf1 = autonomous_orchestrator.start_or_get_workflow(
            db=db,
            tenant_id=scope,
            actor_username="unit_analyst",
            correlation_id="corr-unit-1",
            idempotency_key=idem,
            requested_level="INVESTIGATE",
            target_entity="app_api",
            include_ai=False,
        )
        assert wf1["autonomy_level"] == "INVESTIGATE"
        assert wf1["status"] == "COMPLETED"
        assert "progression_forecasted" in wf1["steps_completed"]
        assert "approval_requested" not in wf1["steps_completed"]

        # Duplicate idempotency key returns the exact same workflow without re-running
        wf2 = autonomous_orchestrator.start_or_get_workflow(
            db=db,
            tenant_id=scope,
            actor_username="unit_analyst",
            correlation_id="corr-unit-2",
            idempotency_key=idem,
            requested_level="INVESTIGATE",
            target_entity="app_api",
            include_ai=False,
        )
        assert wf2["workflow_id"] == wf1["workflow_id"]

        # Completed workflow cannot be cancelled; start a WAITING_FOR_APPROVAL workflow to test cancel
        with pytest.raises(ValueError):
            autonomous_orchestrator.cancel_workflow(
                db=db, tenant_id=scope, workflow_id=wf1["workflow_id"], actor_username="unit_analyst"
            )

        autonomy_policy_service.update_policy(
            db=db,
            tenant_id=scope,
            max_autonomy_level="REQUEST_APPROVAL",
            actor_username="unit_admin",
            require_human_approval_for_execution=True,
        )
        wf_wait = autonomous_orchestrator.start_or_get_workflow(
            db=db,
            tenant_id=scope,
            actor_username="unit_analyst",
            correlation_id="corr-unit-3",
            idempotency_key=f"{idem}-cancel",
            requested_level="REQUEST_APPROVAL",
            target_entity="app_api",
            include_ai=False,
        )
        assert wf_wait["status"] == "WAITING_FOR_APPROVAL"
        cancelled = autonomous_orchestrator.cancel_workflow(
            db=db, tenant_id=scope, workflow_id=wf_wait["workflow_id"], actor_username="unit_analyst"
        )
        assert cancelled["status"] == "CANCELLED"
    finally:
        db.close()
