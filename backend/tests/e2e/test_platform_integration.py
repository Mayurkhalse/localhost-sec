"""
Sprint 05 Full-Platform E2E Integration Suite.
Tests Observability (health/correlation IDs), Workflow A (Simulation -> AEGIS -> AI -> DDPS -> Approval -> Execution),
Workflow B (Cyber Range -> AEGIS -> AI), Workflow E (Unified Overview/Executions/Audit), and RBAC enforcement.
"""

import os
import uuid
import pytest
from fastapi.testclient import TestClient

from backend.app.ai_security.evaluation import build_contract_eval_provider
from backend.app.ai_security.service import ai_security_service
from backend.app.cyber_range.orchestrator import cyber_range_orchestrator
from backend.app.main import app


def _register_and_login(client: TestClient, role: str, suffix: str) -> dict:
    os.environ["BASTIONX_BOOTSTRAP_SECRET"] = "e2e-bootstrap-secret"
    username = f"plat_{role.lower()}_{suffix}"
    hdrs = {"X-Bootstrap-Secret": "e2e-bootstrap-secret"} if role != "VIEWER" else {}
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "username": username,
            "email": f"{username}@bastionx.local",
            "password": "StrongPassword!123",
            "role": role,
        },
        headers=hdrs,
    )
    assert reg.status_code in (200, 201), reg.text
    return {"Authorization": f"Bearer {reg.json()['access_token']}"}


@pytest.mark.e2e
def test_platform_observability_health_and_rbac():
    suffix = uuid.uuid4().hex[:8]
    with TestClient(app) as client:
        live = client.get("/api/v1/health/live", headers={"X-Correlation-ID": f"corr-{suffix}"})
        assert live.status_code == 200
        assert live.json()["status"] == "alive"
        assert live.headers.get("X-Correlation-ID") == f"corr-{suffix}"

        ready = client.get("/api/v1/health/ready")
        assert ready.status_code == 200
        assert ready.json()["database"] == "ok"

        # Detailed health requires authentication
        assert client.get("/api/v1/health/detailed").status_code == 401

        analyst_h = _register_and_login(client, "ANALYST", suffix)
        det = client.get("/api/v1/health/detailed", headers=analyst_h)
        assert det.status_code == 200
        body = det.json()
        assert body["database"]["connected"] is True
        assert "ai_provider" in body
        assert "websocket" in body
        assert "api_key" not in str(body).lower()


@pytest.mark.e2e
def test_platform_workflow_a_simulation_to_aegis_ai_ddps_approval_execution():
    suffix = uuid.uuid4().hex[:8]
    orig_provider = ai_security_service.provider
    orig_engine_provider = ai_security_service.engine.provider

    with TestClient(app) as client:
        viewer_h = _register_and_login(client, "VIEWER", suffix)
        analyst_h = _register_and_login(client, "ANALYST", suffix)
        op_h = _register_and_login(client, "SECURITY_OPERATOR", suffix)

        # 1. Start and stop a real Domain A simulation run
        sim_start = client.post(
            "/api/simulations/start",
            json={
                "environment_id": "ENV-B",
                "experiment_mode": "adaptive",
                "scenario_id": "brute_force",
                "ground_truth_technique_id": "T1110",
            },
        )
        assert sim_start.status_code == 200, sim_start.text
        run_id = sim_start.json()["run_id"]
        sim_stop = client.post(f"/api/simulations/{run_id}/stop")
        assert sim_stop.status_code == 200

        # VIEWER cannot bridge simulation to AEGIS
        assert client.post(f"/api/v1/platform/simulations/{run_id}/sync-aegis", headers=viewer_h).status_code == 403

        # 2. Sync simulation outcomes into AEGIS (Workflow A)
        synced = client.post(f"/api/v1/platform/simulations/{run_id}/sync-aegis", headers=analyst_h)
        assert synced.status_code == 200, synced.text
        s_body = synced.json()
        assert s_body["source_type"] == "domain_a_simulation"
        assert len(s_body["detections"]) >= 1
        assert len(s_body["incidents"]) >= 1
        inc_id = s_body["incidents"][0]["incident_id"]

        # 3. Domain C AI reasoning -> DDPS -> Human Approval -> Trusted Execution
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
            app_id = sub.json()["approval_id"]

            # ANALYST cannot approve
            assert (
                client.post(
                    f"/api/v1/approvals/{app_id}/approve",
                    json={"reason": "Unauthorized"},
                    headers=analyst_h,
                ).status_code
                == 403
            )

            # SECURITY_OPERATOR approves -> EXECUTED
            if sub.json()["approval_status"] == "PENDING":
                dec = client.post(
                    f"/api/v1/approvals/{app_id}/approve",
                    json={"reason": "Platform E2E approved"},
                    headers=op_h,
                )
                assert dec.status_code == 200
                assert dec.json()["status"] == "EXECUTED"
        finally:
            ai_security_service.provider = orig_provider
            ai_security_service.engine.provider = orig_engine_provider

        # 4. Verify Unified Overview, Executions, and Audit Explorer
        ov = client.get("/api/v1/platform/overview", headers=analyst_h)
        assert ov.status_code == 200
        assert ov.json()["simulations"]["total"] >= 1
        assert ov.json()["aegis"]["detections"] >= 1
        assert ov.json()["executions"]["executed"] >= 1

        execs = client.get("/api/v1/platform/executions?limit=10", headers=analyst_h)
        assert execs.status_code == 200
        assert len(execs.json()) >= 1

        aud = client.get("/api/v1/platform/audit?limit=10", headers=analyst_h)
        assert aud.status_code == 200
        assert len(aud.json()) >= 1


@pytest.mark.e2e
def test_platform_workflow_b_cyber_range_to_aegis_to_ai():
    if not cyber_range_orchestrator.is_docker_available():
        pytest.skip("Docker daemon unavailable")

    suffix = uuid.uuid4().hex[:8]
    orig_provider = ai_security_service.provider
    orig_engine_provider = ai_security_service.engine.provider
    range_id = None

    with TestClient(app) as client:
        op_h = _register_and_login(client, "SECURITY_OPERATOR", suffix)
        contract_prov = build_contract_eval_provider()
        ai_security_service.provider = contract_prov
        ai_security_service.engine.provider = contract_prov

        try:
            cr = client.post(
                "/api/v1/cyber-range/create",
                json={"name": f"plat-rng-{suffix}", "scenario_name": "black_sky"},
                headers=op_h,
            )
            assert cr.status_code in (200, 201), cr.text
            range_id = cr.json()["range_id"]

            st = client.post(f"/api/v1/cyber-range/{range_id}/start", headers=op_h)
            assert st.status_code == 200

            tel = client.post(
                f"/api/v1/platform/cyber-range/{range_id}/telemetry",
                json={
                    "source_service": "edge_gateway",
                    "target_service": "app_api",
                    "event_type": "exploit_attempt",
                    "metrics": {"app_exploit_score": 0.94},
                    "run_ai": True,
                },
                headers=op_h,
            )
            assert tel.status_code == 200, tel.text
            body = tel.json()
            assert body["source_type"] == "domain_b_cyber_range"
            assert len(body["detections"]) >= 1
            assert len(body["incidents"]) >= 1
            assert len(body["ai_analyses"]) >= 1
            assert body["ai_analyses"][0]["model_metadata"]["origin"] == "AI_INFERENCE"
        finally:
            ai_security_service.provider = orig_provider
            ai_security_service.engine.provider = orig_engine_provider
            if range_id:
                client.post(f"/api/v1/cyber-range/{range_id}/stop", headers=op_h)
                client.delete(f"/api/v1/cyber-range/{range_id}", headers=op_h)
