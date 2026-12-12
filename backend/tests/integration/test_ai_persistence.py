"""PostgreSQL 16 integration tests for Domain C AIReasoningSession, Result, Recommendation & Feedback."""

import os
import uuid
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from backend.app.aegis.correlation_engine import CorrelationEngine
from backend.app.aegis.detection_engine import DetectionEngine
from backend.app.ai_security.evaluation import build_contract_eval_provider
from backend.app.ai_security.service import AISecurityService
from backend.db.migrations import run_migrations
from backend.db.models import (
    AIReasoningFeedback,
    AIReasoningResult,
    AIReasoningSession,
    AIRecommendation,
    IncidentDetectionLink,
    SecurityIncident,
    SecurityObservation,
    TechniqueDetection,
)
from backend.db.postgres import Base, DEFAULT_DATABASE_URL


@pytest.mark.integration
def test_ai_reasoning_persists_and_reloads_on_postgres():
    url = os.getenv("TEST_POSTGRES_URL") or os.getenv("DATABASE_URL") or DEFAULT_DATABASE_URL
    if "sqlite" in url:
        pytest.skip("PostgreSQL integration test requires PostgreSQL URL")

    eng = create_engine(url, pool_pre_ping=True, connect_args={"connect_timeout": 2})
    try:
        with eng.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:
        pytest.fail(f"PostgreSQL 16 unreachable: {exc}")

    Base.metadata.create_all(bind=eng)
    run_migrations(eng)
    PgSession = sessionmaker(autocommit=False, autoflush=False, bind=eng)

    inc_uuid = None
    reasoning_uuid = None
    det_ids = []
    obs_ids = []
    s = PgSession()
    try:
        dets = DetectionEngine().ingest_and_detect(
            s,
            {
                "source_id": f"pg-ai-{uuid.uuid4().hex[:6]}",
                "source_service": "edge_gateway",
                "target_service": "app_api",
                "event_type": "exploit_attempt",
                "metrics": {"app_exploit_score": 0.92},
            },
        )
        det_ids = [uuid.UUID(d.detection_id) for d in dets]
        obs_ids = [uuid.UUID(d.supporting_observation_id) for d in dets]
        incs = CorrelationEngine().correlate(s, dets)
        inc_id = incs[0].incident_id
        inc_uuid = uuid.UUID(inc_id)

        svc = AISecurityService(provider=build_contract_eval_provider())
        res = svc.analyze_incident(s, inc_id)
        reasoning_uuid = uuid.UUID(res.reasoning_id)
        fb = svc.submit_feedback(s, res.reasoning_id, helpful=True, accurate=True, notes="Accurate T1190 diagnosis")
        assert fb["helpful"] is True
    finally:
        s.close()

    # Reload in fresh session
    s2 = PgSession()
    try:
        assert s2.query(AIReasoningSession).filter_by(reasoning_id=reasoning_uuid).count() == 1
        assert s2.query(AIReasoningResult).filter_by(reasoning_id=reasoning_uuid).count() == 1
        assert s2.query(AIRecommendation).filter_by(reasoning_id=reasoning_uuid).count() >= 1
        assert s2.query(AIReasoningFeedback).filter_by(reasoning_id=reasoning_uuid).count() == 1
    finally:
        if reasoning_uuid:
            s2.query(AIReasoningFeedback).filter_by(reasoning_id=reasoning_uuid).delete()
            s2.query(AIRecommendation).filter_by(reasoning_id=reasoning_uuid).delete()
            s2.query(AIReasoningResult).filter_by(reasoning_id=reasoning_uuid).delete()
            s2.query(AIReasoningSession).filter_by(reasoning_id=reasoning_uuid).delete()
        if inc_uuid:
            s2.query(IncidentDetectionLink).filter_by(incident_id=inc_uuid).delete()
            s2.query(SecurityIncident).filter_by(incident_id=inc_uuid).delete()
        for did in det_ids:
            s2.query(TechniqueDetection).filter_by(detection_id=did).delete()
        for oid in obs_ids:
            s2.query(SecurityObservation).filter_by(event_id=oid).delete()
        s2.commit()
        s2.close()
