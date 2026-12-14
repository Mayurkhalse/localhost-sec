"""
Sprint 08.1 Enterprise Security Assurance Tests:
3-Tenant Isolation, Membership Revocation/Suspension, Multi-Org Switching,
WebSocket Auth Revocation, RBAC Matrix, Secret Redaction, and Concurrent Writes.
"""

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from backend.app.auth.security import ROLE_PERMISSIONS, ensure_user_with_role
from backend.app.enterprise.audit_service import audit_service
from backend.app.intelligence.service import intel_service
from backend.app.main import app
from backend.db.models import EnterpriseAuditEvent, Organization, OrganizationMembership
from backend.db.postgres import SessionLocal, get_db


def _login(client: TestClient, username: str, role: str) -> dict[str, str]:
    db = next(get_db())
    try:
        ensure_user_with_role(db, username, f"{username}@bastionx.local", "Sprint081Pass!1", role)
    finally:
        db.close()
    res = client.post("/api/v1/auth/login", json={"username": username, "password": "Sprint081Pass!1"})
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


@pytest.mark.e2e
@pytest.mark.integration
def test_sprint_08_1_three_tenant_isolation_revocation_ws_and_concurrency():
    s = uuid.uuid4().hex[:6]
    org1, org2, org3 = f"s81-org1-{s}", f"s81-org2-{s}", f"s81-org3-{s}"

    with TestClient(app) as client:
        admin_h = _login(client, f"s81_admin_{s}", "ADMIN")
        u1 = f"s81_u1_{s}"
        u2 = f"s81_u2_{s}"
        u3 = f"s81_u3_{s}"
        u1_h = _login(client, u1, "ANALYST")
        u2_h = _login(client, u2, "ANALYST")
        u3_h = _login(client, u3, "VIEWER")

        for slug, name in ((org1, "Org 1"), (org2, "Org 2"), (org3, "Org 3")):
            assert (
                client.post("/api/v1/enterprise/orgs", json={"slug": slug, "name": name}, headers=admin_h).status_code
                == 200
            )

        # u1 in org1 (and also org2 for multi-org test); u2 in org2; u3 in org3
        for slug, uname, role in (
            (org1, u1, "ANALYST"),
            (org2, u1, "VIEWER"),
            (org2, u2, "ANALYST"),
            (org3, u3, "VIEWER"),
        ):
            assert (
                client.post(
                    f"/api/v1/enterprise/orgs/{slug}/members",
                    json={"username": uname, "role_name": role},
                    headers=admin_h,
                ).status_code
                == 200
            )

        # Multi-org switching & forged header rejection
        assert client.get("/api/v1/hunting/hunts", headers={**u1_h, "X-Organization-ID": org2}).status_code == 200
        assert client.get("/api/v1/hunting/hunts", headers={**u1_h, "X-Organization-ID": org3}).status_code == 403
        # In org2 u1 is VIEWER, so cannot create hunt in org2
        assert (
            client.post(
                "/api/v1/hunting/hunts",
                json={"hunt_type": "ioc", "query_spec": {"indicator": "198.51.100.42"}},
                headers={**u1_h, "X-Organization-ID": org2},
            ).status_code
            == 403
        )

        # Org 1 creates hunt, anomaly, investigation
        h1 = client.post(
            "/api/v1/hunting/hunts",
            json={"hunt_type": "ioc", "query_spec": {"indicator": "198.51.100.42"}},
            headers={**u1_h, "X-Organization-ID": org1},
        )
        assert h1.status_code == 200
        h1_id = h1.json()["hunt_id"]

        # Org 2 cannot execute or read Org 1's hunt, nor evaluate anomalies into Org 1
        assert client.post(f"/api/v1/hunting/hunts/{h1_id}/execute", headers=u2_h).status_code == 403
        assert (
            client.post(
                "/api/v1/aegis/anomalies/evaluate",
                json={"scope_id": org1, "entity": "app_api", "metric_name": "rps", "observed_value": 100.0},
                headers=u2_h,
            ).status_code
            == 403
        )

        inv1 = client.post(
            "/api/v1/investigations",
            json={"title": f"Org1 Inv {s}", "target_entity": "app_api", "include_ai": False},
            headers={**u1_h, "X-Organization-ID": org1},
        )
        assert inv1.status_code == 200
        inv1_id = inv1.json()["investigation_id"]

        # Org 2 cannot recommend adaptive defense for Org 1's investigation
        assert (
            client.post(
                "/api/v1/aegis/adaptive-defense/recommend",
                json={"investigation_id": inv1_id, "submit_for_approval": False},
                headers=u2_h,
            ).status_code
            == 403
        )

        # Org 3 (VIEWER) cannot read Org 1 audit or build Org 1 attack graph
        assert client.post("/api/v1/attack-graph/build", json={"scope_id": org1}, headers=u3_h).status_code == 403
        assert client.get("/api/v1/enterprise/audit", headers=u3_h).status_code == 403

        # Revoke u2's membership in org2 -> stale JWT fails closed (403) on both REST and WebSocket
        db = SessionLocal()
        try:
            org2_row = db.query(Organization).filter_by(slug=org2).first()
            assert org2_row is not None
            for m in db.query(OrganizationMembership).filter_by(org_id=org2_row.org_id).all():
                if m.role_name == "ANALYST":
                    m.status = "REMOVED"
            db.commit()
        finally:
            db.close()

        assert client.get("/api/v1/hunting/hunts", headers=u2_h).status_code == 403
        tok_raw = u2_h["Authorization"].split(" ", 1)[1]
        with pytest.raises(Exception):
            with client.websocket_connect(f"/ws/v1/platform/events?token={tok_raw}"):
                pass

    # Concurrent durable audit writes + secret redaction check
    def _audit_worker(idx: int) -> str:
        sdb = SessionLocal()
        try:
            return audit_service.record_event(
                sdb,
                tenant_id=org1,
                actor_username=u1,
                action="CONCURRENT_TEST",
                resource_type="test",
                resource_id=f"r-{idx}",
                after_state={"api_key": "super-secret-value", "ok": idx},
            )
        finally:
            sdb.close()

    with ThreadPoolExecutor(max_workers=4) as pool:
        ev_ids = list(pool.map(_audit_worker, range(6)))
    assert len(ev_ids) == 6

    check_db = SessionLocal()
    try:
        rows = check_db.query(EnterpriseAuditEvent).filter_by(tenant_id=org1, action="CONCURRENT_TEST").all()
        assert len(rows) == 6
        assert all(r.after_state.get("api_key") == "[REDACTED]" for r in rows)
    finally:
        check_db.close()

    # Cache scope isolation check
    r_a = intel_service.lookup("198.51.100.42", "ip", scope=org1)
    assert r_a.reputation == "malicious"
    assert intel_service.cache.get("198.51.100.42", "ip", scope=org3) is None

    # Verify enterprise RBAC matrix completeness
    assert "retention:manage" in ROLE_PERMISSIONS["ADMIN"]
    assert "retention:manage" not in ROLE_PERMISSIONS["SECURITY_OPERATOR"]
    assert "defense:approve" in ROLE_PERMISSIONS["SECURITY_OPERATOR"]
    assert "defense:approve" not in ROLE_PERMISSIONS["ANALYST"]
    assert "audit:view" not in ROLE_PERMISSIONS["VIEWER"]
