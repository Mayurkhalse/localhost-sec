"""
Sprint 06 Full Pipeline E2E Test:
Multi-stage detection (T1110 -> T1078 -> T1021 -> T1048) -> Correlation & Attack Chain ->
Risk Scoring -> Threat Intelligence Enrichment -> AI Reasoning -> DDPS -> Human Approval -> Execution.
"""

import os
import uuid
import pytest
from fastapi.testclient import TestClient

from backend.app.ai_security.evaluation import build_contract_eval_provider
from backend.app.ai_security.service import ai_security_service
from backend.app.main import app


def _auth(client: TestClient, role: str, suffix: str) -> dict:
    os.environ["BASTIONX_BOOTSTRAP_SECRET"] = "e2e-bootstrap-secret"
    username = f"s6_{role.lower()}_{suffix}"
    hdrs = {"X-Bootstrap-Secret": "e2e-bootstrap-secret"} if role != "VIEWER" else {}
    res = client.post(
        "/api/v1/auth/register",
        json={
            "username": username,
            "email": f"{username}@bastionx.local",
            "password": "StrongPassword!123",
            "role": role,
        },
        headers=hdrs,
    )
    assert res.status_code in (200, 201), res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


@pytest.mark.e2e
def test_sprint_06_advanced_detection_intel_and_defense_e2e():
    suffix = uuid.uuid4().hex[:8]
    src_id = f"rng-s6-{suffix}"
    orig_provider = ai_security_service.provider
    orig_engine_provider = ai_security_service.engine.provider

    with TestClient(app) as client:
        viewer_h = _auth(client, "VIEWER", suffix)
        analyst_h = _auth(client, "ANALYST", suffix)
        op_h = _auth(client, "SECURITY_OPERATOR", suffix)

        # 1. Ingest multi-stage attack telemetry with known malicious synthetic indicator
        events = [
            {
                "source_id": src_id,
                "source_service": "edge_gateway",
                "target_service": "auth_service",
                "event_type": "auth_failure_burst",
                "metrics": {"failed_logins": 25, "source_ip": "198.51.100.42"},
            },
            {
                "source_id": src_id,
                "source_service": "edge_gateway",
                "target_service": "auth_service",
                "event_type": "suspicious_login",
                "metrics": {"login_success": True, "prior_failed_logins": 8, "source_ip": "198.51.100.42"},
            },
            {
                "source_id": src_id,
                "source_service": "ci_runner",
                "target_service": "database",
                "event_type": "lateral_movement",
                "metrics": {"unauthorized_east_west": True},
            },
        ]
        inc_id = None
        for ev in events:
            r = client.post("/api/v1/aegis/telemetry", json=ev, headers=analyst_h)
            assert r.status_code == 200, r.text
            assert len(r.json()["detections"]) >= 1
            inc_id = r.json()["incidents"][0]["incident_id"]
        assert inc_id is not None

        # 2. Verify Attack Chain Correlation & Risk Prioritization
        chain = client.get(f"/api/v1/aegis/incidents/chain/{src_id}", headers=analyst_h)
        assert chain.status_code == 200
        c_body = chain.json()
        assert c_body["incident_count"] >= 3
        assert {"T1110", "T1078", "T1021"}.issubset(set(c_body["techniques"]))
        assert c_body["risk_score"] > 0.0

        # 3. Verify Incident Status Transition (OPEN -> INVESTIGATING)
        tr = client.post(
            f"/api/v1/aegis/incidents/{inc_id}/status", json={"status": "INVESTIGATING"}, headers=analyst_h
        )
        assert tr.status_code == 200
        assert tr.json()["status"] == "INVESTIGATING"

        # 4. Verify Threat Intelligence & Rule APIs + RBAC
        assert client.get("/api/v1/intelligence/lookup?indicator=198.51.100.42").status_code == 401
        intel = client.get("/api/v1/intelligence/lookup?indicator=198.51.100.42", headers=analyst_h)
        assert intel.status_code == 200
        assert intel.json()["reputation"] == "malicious"

        assert (
            client.post(
                "/api/v1/intelligence/rules/AEGIS-RULE-T1078/toggle", json={"enabled": True}, headers=viewer_h
            ).status_code
            == 403
        )
        assert client.get("/api/v1/intelligence/mitre-coverage", headers=analyst_h).status_code == 200
        assert client.get("/api/v1/intelligence/metrics", headers=analyst_h).status_code == 200

        # 5. Enriched AI Reasoning -> DDPS -> Human Approval -> Execution
        contract_prov = build_contract_eval_provider()
        ai_security_service.provider = contract_prov
        ai_security_service.engine.provider = contract_prov
        try:
            reason = client.post("/api/v1/ai/reason", json={"incident_id": inc_id}, headers=analyst_h)
            assert reason.status_code == 200
            assert reason.json()["model_metadata"]["origin"] == "AI_INFERENCE"

            hist = client.get(f"/api/v1/ai/incidents/{inc_id}/analysis", headers=analyst_h)
            rec_id = hist.json()[0]["persisted_recommendations"][0]["recommendation_id"]
            sub = client.post(
                f"/api/v1/ai/incidents/{inc_id}/recommendations",
                json={"recommendation_id": rec_id},
                headers=analyst_h,
            )
            assert sub.status_code == 200
            assert sub.json()["ddps_approved"] is True
            if sub.json()["approval_status"] == "PENDING":
                dec = client.post(
                    f"/api/v1/approvals/{sub.json()['approval_id']}/approve",
                    json={"reason": "Sprint 06 enriched defense approved"},
                    headers=op_h,
                )
                assert dec.status_code == 200
                assert dec.json()["status"] == "EXECUTED"
        finally:
            ai_security_service.provider = orig_provider
            ai_security_service.engine.provider = orig_engine_provider
