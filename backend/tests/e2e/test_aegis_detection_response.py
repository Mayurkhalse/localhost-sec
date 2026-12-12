"""
E2E AEGIS Detection, Correlation, and DefenseStateMachine + DDPS Enforcement Tests.
"""

import os
import uuid
import pytest
from fastapi.testclient import TestClient

from backend.app.main import app


def _get_analyst_headers(client: TestClient, suffix: str) -> dict:
    os.environ["BASTIONX_BOOTSTRAP_SECRET"] = "e2e-bootstrap-secret"
    username = f"e2e_analyst_{suffix}"
    reg = client.post(
        "/api/v1/auth/register",
        json={"username": username, "email": f"{username}@bastionx.local", "password": "StrongPassword!123", "role": "ANALYST"},
        headers={"X-Bootstrap-Secret": "e2e-bootstrap-secret"},
    )
    assert reg.status_code == 201
    return {"Authorization": f"Bearer {reg.json()['access_token']}"}


@pytest.mark.e2e
def test_mitre_catalog_and_aegis_mapping_api_e2e():
    with TestClient(app) as client:
        resp = client.get("/api/mitre/techniques")
        assert resp.status_code == 200
        assert isinstance(resp.json(), (list, dict))


@pytest.mark.e2e
def test_aegis_detection_and_correlation_engine_e2e():
    suffix = uuid.uuid4().hex[:8]
    with TestClient(app) as client:
        headers = _get_analyst_headers(client, suffix)

        # 1. Ingest T1110, T1190, T1048 telemetry events -> DetectionEngine -> CorrelationEngine
        for evt in [
            {"source_id": f"rng-{suffix}", "source_service": "edge_gateway", "target_service": "auth_service", "event_type": "auth_failure_burst", "metrics": {"failed_logins": 25}},
            {"source_id": f"rng-{suffix}", "source_service": "edge_gateway", "target_service": "app_api", "event_type": "exploit_attempt", "metrics": {"app_exploit_score": 0.9}},
            {"source_id": f"rng-{suffix}", "source_service": "app_api", "target_service": "external_ip", "event_type": "egress_anomaly", "metrics": {"egress_mb": 120.0}},
        ]:
            res = client.post("/api/v1/aegis/telemetry", json=evt, headers=headers)
            assert res.status_code == 200
            body = res.json()
            assert len(body["detections"]) >= 1
            assert len(body["incidents"]) >= 1

        dets = client.get("/api/v1/aegis/detections", headers=headers)
        assert dets.status_code == 200
        techs = {d["technique_id"] for d in dets.json()}
        assert {"T1110", "T1190", "T1048"}.issubset(techs)

        incs = client.get("/api/v1/aegis/incidents", headers=headers)
        assert incs.status_code == 200
        assert len(incs.json()) >= 3

        # 2. Propose unsafe defense violating DDPS Ω3 -> must be rejected by DDPS
        unsafe_resp = client.post(
            "/api/v1/aegis/defense/propose",
            json={
                "incident_id": incs.json()[0]["incident_id"],
                "action": [1, 1, 1, 1, 1, 0, 1, 1],
                "current_state": {"lateral_probe_active": True},
            },
            headers=headers,
        )
        assert unsafe_resp.status_code == 200
        assert unsafe_resp.json()["ddps_approved"] is False
        assert unsafe_resp.json()["defense_state"] == "DDPS_REJECTED"
