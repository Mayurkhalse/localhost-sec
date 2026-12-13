"""
Sprint 05.1 Independent Platform Verification & Remediation Tests:
- WebSocket JWT/RBAC enforcement (/ws/v1/platform/events & /ws/v1/experiments/{id})
- Workflow A fresh-session PostgreSQL reload verification
- Workflow D expired approval, invalid action, and duplicate approval protection
"""

import os
import time
import uuid

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from backend.app.main import app
from backend.db.models import SecurityIncident, SimulationRun
from backend.db.postgres import SessionLocal


def _auth_token(client: TestClient, role: str, suffix: str) -> str:
    os.environ["BASTIONX_BOOTSTRAP_SECRET"] = "e2e-bootstrap-secret"
    username = f"s51_{role.lower()}_{suffix}"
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
    return str(res.json()["access_token"])


@pytest.mark.e2e
def test_websocket_rbac_and_platform_event_streaming():
    suffix = uuid.uuid4().hex[:8]
    with TestClient(app) as client:
        # Unauthenticated /ws/v1/platform/events must be rejected (1008)
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/ws/v1/platform/events"):
                pass

        # Invalid token on /ws/v1/experiments/{id} must be rejected
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/ws/v1/experiments/exp-live?token=invalid.jwt.token"):
                pass

        analyst_tok = _auth_token(client, "ANALYST", suffix)
        with client.websocket_connect(f"/ws/v1/platform/events?token={analyst_tok}") as ws:
            handshake = ws.receive_json()
            assert handshake["event_type"] == "websocket.connected"
            assert handshake["experiment_id"] == "platform"


@pytest.mark.e2e
def test_workflow_a_fresh_session_persistence_and_workflow_d_edge_cases():
    suffix = uuid.uuid4().hex[:8]
    with TestClient(app) as client:
        analyst_h = {"Authorization": f"Bearer {_auth_token(client, 'ANALYST', suffix)}"}
        op_h = {"Authorization": f"Bearer {_auth_token(client, 'SECURITY_OPERATOR', suffix)}"}

        # Workflow A: Start & stop simulation -> sync-aegis
        sim = client.post(
            "/api/simulations/start",
            json={
                "environment_id": "ENV-B",
                "experiment_mode": "adaptive",
                "scenario_id": "brute_force",
                "ground_truth_technique_id": "T1110",
            },
        )
        assert sim.status_code == 200
        run_id = sim.json()["run_id"]
        assert client.post(f"/api/simulations/{run_id}/stop").status_code == 200

        synced = client.post(f"/api/v1/platform/simulations/{run_id}/sync-aegis", headers=analyst_h)
        assert synced.status_code == 200
        inc_id = synced.json()["incidents"][0]["incident_id"]

        # Verify records survive in a completely fresh PostgreSQL session
        db = SessionLocal()
        try:
            sim_row = db.query(SimulationRun).filter_by(run_id=uuid.UUID(run_id)).first()
            inc_row = db.query(SecurityIncident).filter_by(incident_id=uuid.UUID(inc_id)).first()
            assert sim_row is not None
            assert inc_row is not None
        finally:
            db.close()

        # Workflow D edge case 1: Invalid action vector rejected (422)
        bad_act = client.post(
            "/api/v1/aegis/defense/propose",
            json={"incident_id": inc_id, "action": [9, 0, 0, 0, 0, 0, 0, 0]},
            headers=analyst_h,
        )
        assert bad_act.status_code in (400, 422)

        # Workflow D edge case 2: Expired approval cannot execute
        exp_prop = client.post(
            "/api/v1/aegis/defense/propose",
            json={
                "incident_id": inc_id,
                "action": [2, 1, 1, 2, 1, 1, 1, 1],
                "require_human_approval": True,
                "approval_ttl_seconds": 1,
            },
            headers=analyst_h,
        )
        assert exp_prop.status_code == 200
        exp_app_id = exp_prop.json()["approval_id"]
        time.sleep(1.2)
        exp_approve = client.post(
            f"/api/v1/approvals/{exp_app_id}/approve",
            json={"reason": "Too late"},
            headers=op_h,
        )
        assert exp_approve.status_code in (400, 409, 410)
