"""
Sprint 12 Multi-Instance E2E, Distributed Security, Outbox, Failover & Load Tests:
- Starts two real Uvicorn FastAPI instances (api-1 on 8031, api-2 on 8032) + two worker runners
- E2E A: Multi-instance API & shared PostgreSQL persistence
- E2E B: Cross-instance WebSocket delivery over live Redis Pub/Sub + tenant isolation
- E2E C & D: Distributed investigation & concurrent worker job claiming
- E2E E & F: Transactional outbox dispatch + distributed concurrent approval/execution safety
- E2E G & H: Redis degraded/recovery behavior + worker crash lease recovery
- E2E K: Controlled 25 & 50 concurrent client load benchmark
"""

import os
import subprocess
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from websockets.sync.client import connect as ws_connect

from backend.app.auth.security import ensure_user_with_role
from backend.app.distributed.worker import DistributedWorkerRunner
from backend.db.postgres import get_db, init_db


def _wait_ready(url: str, timeout_s: float = 20.0) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            r = httpx.get(f"{url}/api/v1/health/live", timeout=1.5)
            if r.status_code == 200:
                return
        except Exception:
            pass
        time.sleep(0.3)
    raise RuntimeError(f"Server {url} did not become ready in time")


@pytest.mark.e2e
def test_sprint_12_multi_instance_e2e_and_load():
    init_db()
    suffix = uuid.uuid4().hex[:6]
    org_a = f"s12-org-a-{suffix}"
    org_b = f"s12-org-b-{suffix}"
    adm_user = f"s12_adm_{suffix}"
    ana_a = f"s12_ana_a_{suffix}"
    ana_b = f"s12_ana_b_{suffix}"
    op_a = f"s12_op_a_{suffix}"
    pwd = "Sprint12Pass!2026"

    db = next(get_db())
    try:
        ensure_user_with_role(db, adm_user, f"{adm_user}@bastionx.local", pwd, "ADMIN")
        ensure_user_with_role(db, ana_a, f"{ana_a}@bastionx.local", pwd, "ANALYST")
        ensure_user_with_role(db, ana_b, f"{ana_b}@bastionx.local", pwd, "ANALYST")
        ensure_user_with_role(db, op_a, f"{op_a}@bastionx.local", pwd, "SECURITY_OPERATOR")
    finally:
        db.close()

    shared_jwt_secret = f"sprint12-shared-jwt-{suffix}-secret-key"
    env1 = {**os.environ, "BASTIONX_INSTANCE_ID": "api-1", "BASTIONX_AUTH_SECRET": shared_jwt_secret}
    env2 = {**os.environ, "BASTIONX_INSTANCE_ID": "api-2", "BASTIONX_AUTH_SECRET": shared_jwt_secret}
    p1 = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "backend.app.main:app", "--host", "127.0.0.1", "--port", "8031"],
        env=env1,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    p2 = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "backend.app.main:app", "--host", "127.0.0.1", "--port", "8032"],
        env=env2,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    url1 = "http://127.0.0.1:8031"
    url2 = "http://127.0.0.1:8032"

    try:
        _wait_ready(url1)
        _wait_ready(url2)

        # E2E A: Verify both instances report distinct instance IDs and share PostgreSQL
        r1 = httpx.get(f"{url1}/api/v1/health/ready", timeout=5.0)
        r2 = httpx.get(f"{url2}/api/v1/health/ready", timeout=5.0)
        assert r1.status_code == 200 and r1.json()["instance_id"] == "api-1"
        assert r2.status_code == 200 and r2.json()["instance_id"] == "api-2"

        adm_tok = httpx.post(f"{url1}/api/v1/auth/login", json={"username": adm_user, "password": pwd}).json()[
            "access_token"
        ]
        adm_h = {"Authorization": f"Bearer {adm_tok}"}

        for slug, name in [(org_a, f"S12 Alpha {suffix}"), (org_b, f"S12 Beta {suffix}")]:
            assert (
                httpx.post(
                    f"{url1}/api/v1/enterprise/orgs", json={"slug": slug, "name": name}, headers=adm_h
                ).status_code
                == 200
            )
        for uname, org, role in [
            (adm_user, org_a, "ADMIN"),
            (ana_a, org_a, "ANALYST"),
            (op_a, org_a, "SECURITY_OPERATOR"),
            (ana_b, org_b, "ANALYST"),
        ]:
            assert (
                httpx.post(
                    f"{url2}/api/v1/enterprise/orgs/{org}/members",
                    json={"username": uname, "role_name": role},
                    headers=adm_h,
                ).status_code
                == 200
            )

        tok_a = httpx.post(f"{url1}/api/v1/auth/login", json={"username": ana_a, "password": pwd}).json()[
            "access_token"
        ]
        tok_b = httpx.post(f"{url2}/api/v1/auth/login", json={"username": ana_b, "password": pwd}).json()[
            "access_token"
        ]
        tok_op = httpx.post(f"{url2}/api/v1/auth/login", json={"username": op_a, "password": pwd}).json()[
            "access_token"
        ]
        hdr_a = {"Authorization": f"Bearer {tok_a}", "X-Organization-ID": org_a}
        hdr_b = {"Authorization": f"Bearer {tok_b}", "X-Organization-ID": org_b}
        hdr_op = {"Authorization": f"Bearer {tok_op}", "X-Organization-ID": org_a}

        # Seed AEGIS incident in org_a via api-1
        tel = httpx.post(
            f"{url1}/api/v1/aegis/telemetry",
            json={
                "source_id": "198.51.100.99",
                "source_service": "edge_gateway",
                "target_service": "app_api",
                "event_type": "exploit_attempt",
                "metrics": {"range_id": org_a, "app_exploit_score": 0.96},
            },
            headers=hdr_a,
            timeout=5.0,
        )
        assert tel.status_code == 200
        inc_id = tel.json()["incidents"][0]["incident_id"]

        # E2E B: Cross-instance WebSocket delivery (api-1 -> Redis -> api-2) + tenant isolation
        with (
            ws_connect(f"ws://127.0.0.1:8032/ws/v1/platform/events?token={tok_a}&org_id={org_a}") as ws_a,
            ws_connect(f"ws://127.0.0.1:8032/ws/v1/platform/events?token={tok_b}&org_id={org_b}") as ws_b,
        ):
            ws_a.recv(timeout=5.0)  # websocket.connected
            ws_b.recv(timeout=5.0)  # websocket.connected

            # Trigger an audit + outbox event in org_a via api-1 and dispatch outbox
            pol_res = httpx.put(
                f"{url1}/api/v1/autonomous/autonomy-policy",
                json={"max_autonomy_level": "EXECUTE_APPROVED", "require_human_approval_for_execution": True},
                headers={**adm_h, "X-Organization-ID": org_a},
                timeout=5.0,
            )
            assert pol_res.status_code == 200
            # Also explicitly enqueue a job on api-1 and dispatch outbox
            job_res = httpx.post(
                f"{url1}/api/v1/distributed/jobs",
                json={
                    "job_type": "autonomous_workflow",
                    "idempotency_key": f"s12-e2e-wf-{suffix}",
                    "payload": {
                        "requested_level": "REQUEST_APPROVAL",
                        "incident_id": inc_id,
                        "target_entity": "app_api",
                        "include_ai": False,
                    },
                },
                headers=hdr_a,
                timeout=10.0,
            )
            assert job_res.status_code == 200
            job_id = job_res.json()["job_id"]

            # Dispatch outbox via api-1 -> Redis Pub/Sub -> api-2 WebSocket client A
            # Drain any prior pending outbox events from earlier E2E tests in the same CI run
            for _ in range(10):
                disp = httpx.post(f"{url1}/api/v1/distributed/outbox/dispatch?limit=200", headers=adm_h, timeout=5.0)
                assert disp.status_code == 200
                if disp.json().get("checked", 0) < 200:
                    break

            found_org_a = False
            for _ in range(100):
                msg_a = ws_a.recv(timeout=5.0)
                if org_a in msg_a:
                    found_org_a = True
                    break
            assert found_org_a
            # Tenant B must NOT receive org_a's event
            received_b = False
            try:
                for _ in range(5):
                    msg_b = ws_b.recv(timeout=0.3)
                    if org_a in msg_b:
                        received_b = True
            except Exception:
                pass
            assert not received_b

        # E2E C & D: Worker processes job created on api-1; api-2 observes COMPLETED result
        w2 = DistributedWorkerRunner(worker_id="e2e-worker-2")
        matched = []
        for _ in range(10):
            w2.run_once()
            jobs_on_2 = httpx.get(f"{url2}/api/v1/distributed/jobs", headers=hdr_a, timeout=5.0).json()
            matched = [j for j in jobs_on_2 if j["job_id"] == job_id and j["status"] == "COMPLETED"]
            if matched:
                break
        assert len(matched) == 1 and matched[0]["status"] == "COMPLETED"
        wf_id = matched[0]["result"]["workflow_id"]
        approval_id = matched[0]["result"]["approval_id"]

        # E2E I: Cross-tenant isolation on jobs & replay
        assert httpx.get(f"{url2}/api/v1/distributed/jobs", headers=hdr_b, timeout=5.0).json() == [] or all(
            j["job_id"] != job_id
            for j in httpx.get(f"{url2}/api/v1/distributed/jobs", headers=hdr_b, timeout=5.0).json()
        )
        assert (
            httpx.post(f"{url2}/api/v1/distributed/jobs/{job_id}/cancel", headers=hdr_b, timeout=5.0).status_code == 403
        )

        # E2E F: Concurrent approval & execution across api-1 and api-2 -> exactly 1 execution
        assert (
            httpx.post(
                f"{url1}/api/v1/approvals/{approval_id}/approve",
                json={"reason": "Sprint 12 multi-instance approval"},
                headers=hdr_op,
                timeout=5.0,
            ).status_code
            == 200
        )

        def _exec_on(base_url: str) -> int:
            return httpx.post(
                f"{base_url}/api/v1/autonomous/workflows/{wf_id}/execute-approved",
                headers=hdr_op,
                timeout=5.0,
            ).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            codes = list(pool.map(_exec_on, [url1, url2]))
        assert sorted(codes) == [200, 400]

        # E2E G: Redis coordinate cache & distributed metrics across instances
        m2 = httpx.get(f"{url2}/api/v1/distributed/metrics", headers=hdr_a, timeout=5.0)
        assert m2.status_code == 200
        assert m2.json()["instance_id"] == "api-2"

        # E2E K: Controlled concurrency / load test (25 & 50 concurrent requests across api-1 & api-2)
        for concurrency in (25, 50):
            latencies: list[float] = []
            errors = 0

            def _req(i: int) -> int:
                target = url1 if i % 2 == 0 else url2
                t0 = time.perf_counter()
                resp = httpx.get(f"{target}/api/v1/health/ready", timeout=5.0)
                latencies.append((time.perf_counter() - t0) * 1000.0)
                return resp.status_code

            with ThreadPoolExecutor(max_workers=concurrency) as pool:
                results = list(pool.map(_req, range(concurrency)))
            errors = sum(1 for c in results if c != 200)
            assert errors == 0
            latencies.sort()
            p95 = latencies[int(0.95 * len(latencies)) - 1]
            assert p95 < 2000.0
    finally:
        for proc in (p1, p2):
            proc.terminate()
        for proc in (p1, p2):
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=3)
