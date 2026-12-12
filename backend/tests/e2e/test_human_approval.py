"""
E2E Workflow D: Human Approval Workflow (Pending, Approve, Reject, Expire, RBAC, Immutable Audit).
"""

import os
import time
import uuid
import pytest
from fastapi.testclient import TestClient

from backend.app.main import app


def _make_user(client: TestClient, role: str, suffix: str) -> dict:
    os.environ["BASTIONX_BOOTSTRAP_SECRET"] = "e2e-bootstrap-secret"
    username = f"e2e_app_{role.lower()}_{suffix}"
    headers = {"X-Bootstrap-Secret": "e2e-bootstrap-secret"} if role != "VIEWER" else {}
    reg = client.post(
        "/api/v1/auth/register",
        json={"username": username, "email": f"{username}@bastionx.local", "password": "StrongPassword!123", "role": role},
        headers=headers,
    )
    assert reg.status_code == 201
    return {"Authorization": f"Bearer {reg.json()['access_token']}"}


@pytest.mark.e2e
def test_human_approval_api_queue_approve_reject_timeout_e2e():
    suffix = uuid.uuid4().hex[:8]
    with TestClient(app) as client:
        analyst_h = _make_user(client, "ANALYST", suffix)
        op_h = _make_user(client, "SECURITY_OPERATOR", suffix)

        # 1. Propose high-impact action requiring human approval
        prop1 = client.post(
            "/api/v1/aegis/defense/propose",
            json={"action": [2, 1, 1, 1, 1, 2, 1, 1], "require_human_approval": True, "approval_ttl_seconds": 60},
            headers=analyst_h,
        )
        assert prop1.status_code == 200
        app1_id = prop1.json()["approval_id"]
        assert prop1.json()["approval_status"] == "PENDING"
        assert prop1.json()["defense_state"] == "PENDING_APPROVAL"

        # 2. Verify pending queue lists it
        pending = client.get("/api/v1/approvals/pending", headers=analyst_h)
        assert pending.status_code == 200
        assert any(a["approval_id"] == app1_id for a in pending.json())

        # 3. ANALYST cannot approve (403 RBAC)
        denied = client.post(f"/api/v1/approvals/{app1_id}/approve", json={"reason": "Should fail"}, headers=analyst_h)
        assert denied.status_code == 403

        # 4. SECURITY_OPERATOR approves -> EXECUTED + duplicate approve fails (409)
        approved = client.post(f"/api/v1/approvals/{app1_id}/approve", json={"reason": "Verified containment"}, headers=op_h)
        assert approved.status_code == 200
        assert approved.json()["status"] == "EXECUTED"

        dup = client.post(f"/api/v1/approvals/{app1_id}/approve", json={"reason": "Duplicate"}, headers=op_h)
        assert dup.status_code == 409

        # 5. Rejection test
        prop2 = client.post(
            "/api/v1/aegis/defense/propose",
            json={"action": [2, 1, 1, 1, 1, 2, 1, 1], "require_human_approval": True, "approval_ttl_seconds": 60},
            headers=analyst_h,
        )
        app2_id = prop2.json()["approval_id"]
        rej = client.post(f"/api/v1/approvals/{app2_id}/reject", json={"reason": "Too disruptive"}, headers=op_h)
        assert rej.status_code == 200
        assert rej.json()["status"] == "REJECTED"

        # 6. Expiration test (1s TTL)
        prop3 = client.post(
            "/api/v1/aegis/defense/propose",
            json={"action": [2, 1, 1, 1, 1, 2, 1, 1], "require_human_approval": True, "approval_ttl_seconds": 1},
            headers=analyst_h,
        )
        app3_id = prop3.json()["approval_id"]
        time.sleep(1.2)
        exp_try = client.post(f"/api/v1/approvals/{app3_id}/approve", json={"reason": "Late"}, headers=op_h)
        assert exp_try.status_code == 409

        # 7. Audit trail exists
        audit = client.get(f"/api/v1/approvals/{app1_id}/audit", headers=analyst_h)
        assert audit.status_code == 200
        assert len(audit.json()) >= 3

        # 8. Concurrent approve vs reject race: only one succeeds, other gets 409
        import concurrent.futures

        prop4 = client.post(
            "/api/v1/aegis/defense/propose",
            json={"action": [2, 1, 1, 1, 1, 2, 1, 1], "require_human_approval": True, "approval_ttl_seconds": 60},
            headers=analyst_h,
        )
        app4_id = prop4.json()["approval_id"]

        def _decide(endpoint: str) -> int:
            return client.post(f"/api/v1/approvals/{app4_id}/{endpoint}", json={"reason": "race"}, headers=op_h).status_code

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
            codes = sorted(ex.map(_decide, ["approve", "reject"]))
        assert codes == [200, 409]
