"""
Sprint 06.2 Provider Fallback, Circuit Breaker State Transitions, and Recovery Tests.
"""

import time
import uuid
from unittest.mock import MagicMock

import httpx

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.aegis.correlation_engine import correlation_engine
from backend.app.aegis.detection_engine import detection_engine
from backend.app.ai_security.config import AISecurityConfig
from backend.app.ai_security.gemma_provider import GemmaProvider
from backend.app.ai_security.service import AISecurityService
from backend.db.postgres import Base


def _http_resp(status_code: int, json_body: dict | None = None, headers: dict | None = None) -> MagicMock:
    r = MagicMock()
    r.status_code = status_code
    r.headers = headers or {}
    if status_code >= 400:
        r.raise_for_status.side_effect = httpx.HTTPStatusError(f"HTTP {status_code}", request=MagicMock(), response=r)
    else:
        r.raise_for_status.return_value = None
    if json_body is not None:
        r.json.return_value = json_body
    return r


def test_sprint_06_2_fallback_and_circuit_breaker_recovery():
    cfg = AISecurityConfig(
        enabled=True,
        provider="gemini",
        model="gemma-4-26b-a4b-it",
        api_key="test-key-not-real",
        max_retries=0,
        circuit_failure_threshold=2,
        circuit_recovery_s=0.2,
    )
    mock_client = MagicMock()
    prov = GemmaProvider(config=cfg, client=mock_client)
    svc = AISecurityService(config=cfg, provider=prov)

    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    TestSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = TestSession()
    try:
        dets = detection_engine.ingest_and_detect(
            db,
            {
                "source_id": "198.51.100.42",
                "source_service": "edge_gateway",
                "target_service": "app_api",
                "event_type": "exploit_attempt",
                "metrics": {"range_id": f"cb-test-{uuid.uuid4().hex[:6]}", "app_exploit_score": 0.95},
            },
        )
        inc_id = correlation_engine.correlate(db, dets)[0].incident_id

        # 1. HTTP 503 -> failure 1
        mock_client.post.return_value = _http_resp(503)
        res1 = svc.analyze_incident(db, inc_id)
        assert res1.model_metadata.origin == "DETERMINISTIC_FALLBACK"
        assert res1.threat_assessment.severity in ("HIGH", "CRITICAL")
        assert res1.recommended_actions

        # 2. HTTP 429 -> failure 2 -> trips circuit breaker OPEN
        mock_client.post.return_value = _http_resp(429, headers={"Retry-After": "0"})
        res2 = svc.analyze_incident(db, inc_id)
        assert res2.model_metadata.origin == "DETERMINISTIC_FALLBACK"
        assert prov.circuit_breaker.stats()["state"] == "OPEN"

        # 3. Timeout check on fresh provider
        t_cfg = AISecurityConfig(
            enabled=True,
            provider="gemini",
            model="gemma-4-26b-a4b-it",
            api_key="test-key-not-real",
            max_retries=0,
        )
        t_client = MagicMock()
        t_client.post.side_effect = httpx.ReadTimeout("timeout")
        t_svc = AISecurityService(config=t_cfg, provider=GemmaProvider(config=t_cfg, client=t_client))
        res_to = t_svc.analyze_incident(db, inc_id)
        assert res_to.model_metadata.origin == "DETERMINISTIC_FALLBACK"

        # 4. Wait for cooldown -> HALF_OPEN -> HTTP 200 -> CLOSED
        time.sleep(0.25)
        valid_ai_json = (
            '{"summary":"Confirmed exploit attempt","threat_assessment":{"severity":"CRITICAL","confidence":0.9,'
            '"reasoning":"Confirmed T1190 exploit"},"attack_analysis":{"techniques":["T1190"],'
            '"attack_stage":"Exploitation","observed_behaviors":["exploit_attempt"]},"evidence":[],'
            '"recommended_actions":[{"action_type":"edge_rate_limit_level","target_level":2,'
            '"rationale":"Contain exploit","expected_effect":"Reduce ingress abuse","risk":"MEDIUM",'
            '"requires_approval":true}],"uncertainties":[],"additional_data_required":[]}'
        )
        mock_client.post.return_value = _http_resp(
            200,
            json_body={
                "candidates": [{"content": {"parts": [{"text": valid_ai_json}]}}],
                "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 80},
            },
        )
        res_rec = svc.analyze_incident(db, inc_id)
        assert res_rec.model_metadata.origin == "AI_INFERENCE"
        assert prov.circuit_breaker.stats()["state"] == "CLOSED"
    finally:
        db.close()
