"""
E2E Workflow A: Real Per-Run Cyber-Range Lifecycle & Auth/RBAC Gate.
Verifies deny-by-default Auth/RBAC, per-run isolated Docker cyber-range creation,
topology & container health inspection, stop, and cleanup.
"""

import os
import subprocess
import uuid
import pytest
from fastapi.testclient import TestClient

from backend.app.main import app


def _docker_available() -> bool:
    try:
        res = subprocess.run(["docker", "version", "--format", "{{.Server.Version}}"], capture_output=True, text=True, timeout=5)
        return res.returncode == 0
    except Exception:
        return False


def _register_and_login(client: TestClient, role: str, suffix: str) -> str:
    os.environ["BASTIONX_BOOTSTRAP_SECRET"] = "e2e-bootstrap-secret"
    username = f"e2e_{role.lower()}_{suffix}"
    headers = {"X-Bootstrap-Secret": "e2e-bootstrap-secret"} if role != "VIEWER" else {}
    reg = client.post(
        "/api/v1/auth/register",
        json={"username": username, "email": f"{username}@bastionx.local", "password": "StrongPassword!123", "role": role},
        headers=headers,
    )
    assert reg.status_code == 201
    return reg.json()["access_token"]


@pytest.mark.e2e
def test_simulation_lifecycle_start_status_stop_e2e():
    with TestClient(app) as client:
        start_resp = client.post(
            "/api/simulations/start",
            json={
                "environment_id": "ENV-B",
                "scenario_id": "brute_force",
                "experiment_mode": "adaptive",
                "ground_truth_technique_id": "T1110",
            },
        )
        assert start_resp.status_code == 200
        run_data = start_resp.json()
        run_id = run_data["run_id"]
        assert run_data["status"] in ("started", "running", "RUNNING", "initializing", "INITIALIZING")

        status_resp = client.get(f"/api/simulations/{run_id}/results")
        assert status_resp.status_code == 200

        stop_resp = client.post(f"/api/simulations/{run_id}/stop")
        assert stop_resp.status_code == 200
        assert stop_resp.json()["status"].lower() in ("completed", "stopped")

        assert client.post(f"/api/simulations/{run_id}/stop").status_code == 200


@pytest.mark.e2e
def test_domain_b_per_run_isolated_cyber_range_creation_and_auth_gate():
    if not _docker_available():
        pytest.fail("Docker daemon required for real Domain B Cyber-Range E2E")

    suffix = uuid.uuid4().hex[:8]
    with TestClient(app) as client:
        # 1. Unauthenticated denied (401)
        unauth = client.post("/api/v1/cyber-range/create", json={"name": f"unauth-{suffix}"})
        assert unauth.status_code == 401

        # 2. VIEWER denied (403)
        viewer_tok = _register_and_login(client, "VIEWER", suffix)
        forbidden = client.post(
            "/api/v1/cyber-range/create",
            json={"name": f"viewer-{suffix}"},
            headers={"Authorization": f"Bearer {viewer_tok}"},
        )
        assert forbidden.status_code == 403

        # 3. SECURITY_OPERATOR creates, inspects, stops, and cleans up real Docker range
        op_tok = _register_and_login(client, "SECURITY_OPERATOR", suffix)
        op_headers = {"Authorization": f"Bearer {op_tok}"}
        range_id = None
        try:
            created = client.post(
                "/api/v1/cyber-range/create",
                json={"name": f"e2e-range-{suffix}", "scenario_name": "black_sky"},
                headers=op_headers,
            )
            assert created.status_code == 200
            data = created.json()
            range_id = data["range_id"]
            assert data["state"] == "RUNNING"
            assert data["isolation_mode"] == "internal_bridge"
            assert len(data["containers"]) == 3

            topo = client.get(f"/api/v1/cyber-range/{range_id}/topology", headers=op_headers)
            assert topo.status_code == 200
            assert "edge_gateway" in topo.json()["topology"]["nodes"]

            containers = client.get(f"/api/v1/cyber-range/{range_id}/containers", headers=op_headers)
            assert containers.status_code == 200
            assert all(c["health_status"] == "healthy" for c in containers.json())

            stopped = client.post(f"/api/v1/cyber-range/{range_id}/stop", headers=op_headers)
            assert stopped.status_code == 200
            assert stopped.json()["state"] == "STOPPED"
        finally:
            if range_id:
                cleaned = client.delete(f"/api/v1/cyber-range/{range_id}", headers=op_headers)
                assert cleaned.status_code == 200
                assert cleaned.json()["state"] == "CLEANED"
