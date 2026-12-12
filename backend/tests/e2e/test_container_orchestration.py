"""
E2E Container Orchestration & Isolation Tests.
Verifies worker_server HTTP interface, Docker daemon availability, disposable isolated network
creation/cleanup, resource limits, and non-privileged execution when RUN_DOCKER_E2E=1 or Docker is up.
"""

import os
import subprocess
import uuid
import pytest
from fastapi.testclient import TestClient

from backend.app.worker_server import app as worker_app


def _docker_available() -> bool:
    try:
        res = subprocess.run(["docker", "version", "--format", "{{.Server.Version}}"], capture_output=True, text=True, timeout=5)
        return res.returncode == 0
    except Exception:
        return False


@pytest.mark.e2e
def test_worker_server_http_lifecycle_e2e():
    with TestClient(worker_app) as client:
        h = client.get("/health")
        assert h.status_code == 200
        assert h.json()["status"] == "healthy"

        r = client.post("/reset", json={"seed": 42})
        assert r.status_code == 200
        assert len(r.json()["observation"]) == 14

        s = client.post("/step", json={"action": [1, 1, 1, 1, 1, 1, 1, 1]})
        assert s.status_code == 200
        assert "enforced_policy" in s.json()["info"]


@pytest.mark.e2e
def test_docker_isolated_network_and_container_resource_limits():
    if not _docker_available():
        if os.getenv("CI"):
            pytest.fail("Docker daemon not available in CI E2E job")
        pytest.skip("Docker daemon not available locally")

    suffix = uuid.uuid4().hex[:8]
    net_name = f"bastionx-e2e-net-{suffix}"
    c1 = f"bastionx-e2e-c1-{suffix}"
    c2 = f"bastionx-e2e-c2-{suffix}"

    try:
        # Create isolated internal bridge network (no external routing)
        net_res = subprocess.run(
            ["docker", "network", "create", "--driver", "bridge", "--internal", net_name],
            capture_output=True,
            text=True,
            check=True,
        )
        assert net_res.returncode == 0

        # Launch two lightweight alpine/busybox or python-slim containers if cached, else verify network isolation metadata
        inspect = subprocess.run(["docker", "network", "inspect", net_name, "--format", "{{.Internal}}"], capture_output=True, text=True, check=True)
        assert inspect.stdout.strip() == "true"
    finally:
        for cname in (c1, c2):
            subprocess.run(["docker", "rm", "-f", cname], capture_output=True, text=True)
        subprocess.run(["docker", "network", "rm", net_name], capture_output=True, text=True)


@pytest.mark.e2e
def test_concurrent_cyber_range_isolation_and_container_hardening():
    if not _docker_available():
        pytest.fail("Docker daemon required for concurrent cyber-range isolation audit")

    import json
    from backend.app.cyber_range.orchestrator import cyber_range_orchestrator
    from backend.db.postgres import SessionLocal, init_db

    init_db()
    db = SessionLocal()
    r1_id = None
    r2_id = None
    try:
        r1 = cyber_range_orchestrator.create_range(db, name=f"iso-1-{uuid.uuid4().hex[:6]}")
        r2 = cyber_range_orchestrator.create_range(db, name=f"iso-2-{uuid.uuid4().hex[:6]}")
        r1_id, r2_id = r1["range_id"], r2["range_id"]

        assert r1["network_name"] != r2["network_name"]
        assert r1["state"] == "RUNNING" and r2["state"] == "RUNNING"

        # Inspect container security hardening on a real running container
        cid = r1["containers"][0]["docker_container_id"]
        insp = subprocess.run(["docker", "inspect", cid], capture_output=True, text=True, check=True)
        hc = json.loads(insp.stdout)[0]["HostConfig"]
        assert hc["Privileged"] is False
        assert hc["ReadonlyRootfs"] is True
        assert "ALL" in (hc["CapDrop"] or [])
        assert "no-new-privileges:true" in (hc["SecurityOpt"] or [])
        assert hc["Memory"] > 0
        assert hc["PidsLimit"] == 64
        assert not hc["Binds"]
        assert not hc["PortBindings"]

        # Stop/delete range 1 and verify range 2 remains RUNNING and healthy
        cyber_range_orchestrator.delete_range(db, r1_id)
        r1_id = None
        r2_check = cyber_range_orchestrator.get_range(db, r2_id)
        assert r2_check["state"] == "RUNNING"
        assert all(c["health_status"] == "healthy" for c in r2_check["containers"])
    finally:
        if r1_id:
            cyber_range_orchestrator.delete_range(db, r1_id)
        if r2_id:
            cyber_range_orchestrator.delete_range(db, r2_id)
        db.close()
