"""Integration tests: AEGIS telemetry -> detection -> correlation -> Domain C AI reasoning (online & offline)."""

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.aegis.correlation_engine import CorrelationEngine
from backend.app.aegis.detection_engine import DetectionEngine
from backend.app.ai_security.config import AISecurityConfig
from backend.app.ai_security.evaluation import build_contract_eval_provider
from backend.app.ai_security.gemma_provider import GemmaProvider
from backend.app.ai_security.schemas import OperatingState, ResponseOrigin
from backend.app.ai_security.service import AISecurityService
from backend.db.postgres import Base
from backend.db.seed import seed_database


def test_aegis_to_ai_reasoning_online_and_offline_fallback():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    db = Session()
    seed_database(db)

    try:
        det_eng = DetectionEngine()
        corr_eng = CorrelationEngine()
        dets = det_eng.ingest_and_detect(
            db,
            {
                "source_id": "rng-int-1",
                "source_service": "edge_gateway",
                "target_service": "auth_service",
                "event_type": "auth_failure_burst",
                "metrics": {"failed_logins": 35},
            },
        )
        incs = corr_eng.correlate(db, dets)
        inc_id = incs[0].incident_id

        # 1. Online contract provider
        online_svc = AISecurityService(provider=build_contract_eval_provider())
        res_online = online_svc.analyze_incident(db, inc_id)
        assert res_online.model_metadata.origin == ResponseOrigin.AI_INFERENCE
        assert res_online.validation_status == "VERIFIED"
        assert "T1110" in res_online.attack_analysis.techniques

        # 2. Offline provider fallback (no fabricated AI claims)
        offline_cfg = AISecurityConfig(enabled=True, provider="gemini", api_key="", fallback_enabled=True)
        offline_svc = AISecurityService(provider=GemmaProvider(config=offline_cfg), config=offline_cfg)
        res_offline = offline_svc.analyze_incident(db, inc_id)
        assert res_offline.model_metadata.origin == ResponseOrigin.DETERMINISTIC_FALLBACK
        assert res_offline.model_metadata.operating_state == OperatingState.OFFLINE
        assert res_offline.validation_status == "FALLBACK"
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)
