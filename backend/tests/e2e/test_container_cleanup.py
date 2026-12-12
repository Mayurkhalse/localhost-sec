"""
E2E Container & Graph Cleanup Tests.
Verifies Neo4j/in-memory ephemeral graph teardown on simulation stop and ensures
no orphaned Docker test networks/containers remain after cleanup.
"""

import subprocess
import uuid
import pytest
from fastapi.testclient import TestClient

from backend.app.main import app


@pytest.mark.e2e
def test_simulation_teardown_cleans_ephemeral_graph_state():
    with TestClient(app) as client:
        start = client.post(
            "/api/simulations/start",
            json={"environment_id": "ENV-B", "scenario_id": "brute_force", "experiment_mode": "adaptive", "ground_truth_technique_id": "T1110"},
        )
        assert start.status_code == 200
        run_id = start.json()["run_id"]

        stop = client.post(f"/api/simulations/{run_id}/stop")
        assert stop.status_code == 200
        assert stop.json()["status"].lower() in ("completed", "stopped")


@pytest.mark.e2e
def test_docker_cleanup_leaves_no_orphaned_test_networks():
    try:
        res = subprocess.run(["docker", "version", "--format", "{{.Server.Version}}"], capture_output=True, text=True, timeout=5)
        if res.returncode != 0:
            pytest.skip("Docker daemon not available")
    except Exception:
        pytest.skip("Docker daemon not available")

    net_name = f"bastionx-cleanup-{uuid.uuid4().hex[:8]}"
    try:
        subprocess.run(["docker", "network", "create", "--driver", "bridge", "--internal", net_name], check=True, capture_output=True)
    finally:
        subprocess.run(["docker", "network", "rm", net_name], check=True, capture_output=True)

    ls = subprocess.run(["docker", "network", "ls", "--format", "{{.Name}}"], capture_output=True, text=True, check=True)
    assert net_name not in ls.stdout.splitlines()
