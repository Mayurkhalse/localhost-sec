"""
Sprint 07 End-to-End Acceptance Workflows A-F & RBAC/Cross-Range Security Tests.
"""

import uuid

from fastapi.testclient import TestClient

from backend.app.auth.security import ensure_user_with_role
from backend.app.main import app
from backend.db.postgres import get_db


def _hdrs(client: TestClient, role: str, suffix: str) -> dict[str, str]:
    uname = f"s7_{role.lower()}_{suffix}"
    db = next(get_db())
    try:
        ensure_user_with_role(db, uname, f"{uname}@bastionx.local", "Sprint07Pass!1", role)
    finally:
        db.close()
    res = client.post("/api/v1/auth/login", json={"username": uname, "password": "Sprint07Pass!1"})
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_sprint_07_workflows_a_through_f_and_rbac():
    suffix = uuid.uuid4().hex[:6]
    scope_a = f"s7-range-a-{suffix}"
    scope_b = f"s7-range-b-{suffix}"

    with TestClient(app) as client:
        # Unauthenticated denied
        assert client.post("/api/v1/hunting/hunts", json={"hunt_type": "ioc", "query_spec": {}}).status_code == 401

        viewer_h = _hdrs(client, "VIEWER", suffix)
        analyst_h = _hdrs(client, "ANALYST", suffix)
        op_h = _hdrs(client, "SECURITY_OPERATOR", suffix)

        # VIEWER cannot create hunts
        assert (
            client.post(
                "/api/v1/hunting/hunts", json={"hunt_type": "ioc", "query_spec": {}}, headers=viewer_h
            ).status_code
            == 403
        )

        # Seed AEGIS incident in scope_a
        tel = client.post(
            "/api/v1/aegis/telemetry",
            json={
                "source_id": "198.51.100.42",
                "source_service": "edge_gateway",
                "target_service": "app_api",
                "event_type": "exploit_attempt",
                "metrics": {"range_id": scope_a, "app_exploit_score": 0.95},
            },
            headers=analyst_h,
        )
        assert tel.status_code == 200
        inc_id = tel.json()["incidents"][0]["incident_id"]

        # Workflow C: Behavioral Anomaly baseline -> anomaly
        for i in range(5):
            r = client.post(
                "/api/v1/aegis/anomalies/evaluate",
                json={"scope_id": scope_a, "entity": "app_api", "metric_name": "rps", "observed_value": 50.0 + i},
                headers=analyst_h,
            )
            assert r.status_code == 200
        spike = client.post(
            "/api/v1/aegis/anomalies/evaluate",
            json={"scope_id": scope_a, "entity": "app_api", "metric_name": "rps", "observed_value": 950.0},
            headers=analyst_h,
        )
        assert spike.status_code == 200
        assert spike.json()["status"] == "ANOMALY"

        # Workflow A: Proactive Threat Hunting + cross-range isolation
        hunt_create = client.post(
            "/api/v1/hunting/hunts",
            json={"hunt_type": "ioc", "query_spec": {"indicator": "198.51.100.42"}, "scope_id": scope_a},
            headers=analyst_h,
        )
        assert hunt_create.status_code == 200
        hunt_id = hunt_create.json()["hunt_id"]
        hunt_exec = client.post(f"/api/v1/hunting/hunts/{hunt_id}/execute", headers=analyst_h)
        assert hunt_exec.status_code == 200
        assert hunt_exec.json()["match_count"] >= 1
        assert client.get(f"/api/v1/hunting/hunts/{hunt_id}?scope_id={scope_b}", headers=analyst_h).status_code == 403

        # Workflow B: Attack Graph
        graph_res = client.post(
            "/api/v1/attack-graph/build",
            json={"scope_id": scope_a, "incident_id": inc_id, "max_depth": 4},
            headers=viewer_h,
        )
        assert graph_res.status_code == 200
        assert len(graph_res.json()["nodes"]) >= 3
        assert len(graph_res.json()["attack_paths"]) >= 1

        # Workflow D: Cross-Domain Investigation
        inv_res = client.post(
            "/api/v1/investigations",
            json={
                "title": f"Sprint 07 Investigation {suffix}",
                "target_entity": "app_api",
                "incident_id": inc_id,
                "scope_id": scope_a,
                "include_ai": False,
            },
            headers=analyst_h,
        )
        assert inv_res.status_code == 200
        inv_body = inv_res.json()
        assert len(inv_body["confirmed_evidence"]) >= 1
        assert (
            client.get(
                f"/api/v1/investigations/{inv_body['investigation_id']}?scope_id={scope_b}", headers=analyst_h
            ).status_code
            == 403
        )

        # Workflow E: Adaptive Defense -> DDPS -> Human Approval (ANALYST blocked, OPERATOR approves)
        rec_res = client.post(
            "/api/v1/aegis/adaptive-defense/recommend",
            json={"incident_id": inc_id, "investigation_id": inv_body["investigation_id"], "submit_for_approval": True},
            headers=analyst_h,
        )
        assert rec_res.status_code == 200
        rec_body = rec_res.json()
        assert rec_body["ddps_allowed"] is True
        assert rec_body["requires_human_approval"] is True
        app_id = rec_body["approval_id"]
        assert (
            client.post(f"/api/v1/approvals/{app_id}/approve", json={"reason": "no"}, headers=analyst_h).status_code
            == 403
        )
        ok_app = client.post(f"/api/v1/approvals/{app_id}/approve", json={"reason": "Sprint 07 approved"}, headers=op_h)
        assert ok_app.status_code == 200
        assert ok_app.json()["status"] == "EXECUTED"
