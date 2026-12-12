"""Integration tests: Domain C AI recommendation -> DefenseStateMachine -> DDPS Ω1–Ω5 -> Human Approval."""

import uuid
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.aegis.correlation_engine import CorrelationEngine
from backend.app.aegis.defense_state_machine import DefenseStateMachine
from backend.app.aegis.detection_engine import DetectionEngine
from backend.app.ai_security.evaluation import build_contract_eval_provider
from backend.app.ai_security.service import AISecurityService
from backend.app.auth.security import ensure_user_with_role
from backend.db.models import AIRecommendation
from backend.db.postgres import Base
from backend.db.seed import seed_database


def test_ai_recommendation_enforces_ddps_and_human_approval():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    db = Session()
    seed_database(db)

    try:
        op_user = ensure_user_with_role(
            db, "int_op", "int_op@bastionx.local", "StrongPassword!123", "SECURITY_OPERATOR"
        )
        dets = DetectionEngine().ingest_and_detect(
            db,
            {
                "source_id": "rng-ddps-1",
                "source_service": "edge_gateway",
                "target_service": "auth_service",
                "event_type": "auth_failure_burst",
                "metrics": {"failed_logins": 25},
            },
        )
        incs = CorrelationEngine().correlate(db, dets)
        inc_id = incs[0].incident_id

        svc = AISecurityService(provider=build_contract_eval_provider())
        res = svc.analyze_incident(db, inc_id, requested_by_user_id=str(op_user.user_id))
        rec_row = db.query(AIRecommendation).filter_by(reasoning_id=uuid.UUID(res.reasoning_id)).first()
        assert rec_row is not None

        sm = DefenseStateMachine()
        # 1. Unsafe state violating Ω1 (auth_service_disabled) must be blocked by DDPS even for AI recommendations
        blocked = svc.submit_recommendation(
            db, str(rec_row.recommendation_id), current_state={"auth_service_disabled": True}
        )
        # Use fresh SM or inspect
        assert blocked.ddps_approved is False
        assert blocked.defense_state == "DDPS_REJECTED"

        # 2. Safe state escalates to PENDING_APPROVAL, then operator approves -> EXECUTED
        rec_row.status = "PROPOSED"
        db.commit()
        sub = svc.submit_recommendation(db, str(rec_row.recommendation_id), current_state={})
        assert sub.ddps_approved is True
        assert sub.approval_status == "PENDING"
        decided = sm.decide_approval(
            db,
            approval_id=sub.approval_id,
            approve=True,
            actor_user_id=str(op_user.user_id),
            actor_username=op_user.username,
            reason="Verified AI recommendation",
        )
        assert decided["status"] == "EXECUTED"
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)
