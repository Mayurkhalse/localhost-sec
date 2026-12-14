"""
Sprint 09.1 Enterprise Workspace & Organization Switching Security Verification Tests:
Covers single/multi-org users, ADMIN/ANALYST/VIEWER switching & RBAC restrictions,
suspended/revoked memberships, unauthorized org IDs, WebSocket reconnection, and
cross-tenant API access after switching.
"""

import uuid

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from backend.app.auth.security import ensure_user_with_role
from backend.app.main import app
from backend.db.models import EnterpriseAuditEvent, Organization, OrganizationMembership
from backend.db.postgres import SessionLocal, get_db


def _login(client: TestClient, username: str, role: str) -> dict[str, str]:
    db = next(get_db())
    try:
        ensure_user_with_role(db, username, f"{username}@bastionx.local", "Sprint091Pass!1", role)
    finally:
        db.close()
    res = client.post("/api/v1/auth/login", json={"username": username, "password": "Sprint091Pass!1"})
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _set_membership_status(org_slug: str, username: str, status: str) -> None:
    from backend.db.models import User

    db = SessionLocal()
    try:
        org = db.query(Organization).filter_by(slug=org_slug).first()
        user = db.query(User).filter_by(username=username).first()
        assert org is not None and user is not None
        mem = db.query(OrganizationMembership).filter_by(org_id=org.org_id, user_id=user.user_id).first()
        assert mem is not None
        mem.status = status
        db.commit()
    finally:
        db.close()


@pytest.mark.e2e
@pytest.mark.integration
def test_sprint_09_1_workspace_switching_security_and_rbac():
    s = uuid.uuid4().hex[:6]
    org1, org2, org3 = f"s91-o1-{s}", f"s91-o2-{s}", f"s91-o3-{s}"

    with TestClient(app) as client:
        admin_h = _login(client, f"s91_adm_{s}", "ADMIN")
        analyst = f"s91_an_{s}"
        viewer = f"s91_vw_{s}"
        single_u = f"s91_sg_{s}"
        susp_u = f"s91_su_{s}"
        rev_u = f"s91_rv_{s}"

        analyst_h = _login(client, analyst, "ANALYST")
        viewer_h = _login(client, viewer, "VIEWER")
        single_h = _login(client, single_u, "ANALYST")
        susp_h = _login(client, susp_u, "ANALYST")
        rev_h = _login(client, rev_u, "ANALYST")

        for slug, name in ((org1, "Alpha Workspace"), (org2, "Beta Workspace"), (org3, "Gamma Workspace")):
            assert (
                client.post("/api/v1/enterprise/orgs", json={"slug": slug, "name": name}, headers=admin_h).status_code
                == 200
            )

        # Assign memberships:
        # - admin in org1 & org2
        # - single_u in org1 only
        # - analyst in org1 (ANALYST) & org2 (VIEWER)
        # - viewer in org1 (VIEWER)
        # - susp_u in org1 (later SUSPENDED), rev_u in org1 (later REMOVED)
        for slug, uname, role in (
            (org1, f"s91_adm_{s}", "ADMIN"),
            (org2, f"s91_adm_{s}", "ADMIN"),
            (org1, single_u, "ANALYST"),
            (org1, analyst, "ANALYST"),
            (org2, analyst, "VIEWER"),
            (org1, viewer, "VIEWER"),
            (org1, susp_u, "ANALYST"),
            (org1, rev_u, "ANALYST"),
        ):
            assert (
                client.post(
                    f"/api/v1/enterprise/orgs/{slug}/members",
                    json={"username": uname, "role_name": role},
                    headers=admin_h,
                ).status_code
                == 200
            )

        # 1. User with one organization
        sg_orgs = client.get("/api/v1/enterprise/orgs", headers=single_h)
        assert sg_orgs.status_code == 200
        assert [o["slug"] for o in sg_orgs.json()] == [org1]
        assert client.post("/api/v1/enterprise/orgs/switch", json={"org_id": org2}, headers=single_h).status_code == 403

        # 2 & 3. ADMIN switching between authorized organizations + audit event
        sw_a1 = client.post("/api/v1/enterprise/orgs/switch", json={"org_id": org1}, headers=admin_h)
        assert sw_a1.status_code == 200
        assert sw_a1.json()["slug"] == org1
        sw_a2 = client.post("/api/v1/enterprise/orgs/switch", json={"org_id": org2}, headers=admin_h)
        assert sw_a2.status_code == 200
        assert sw_a2.json()["slug"] == org2
        # Unauthorized org3 switch fails for ADMIN without membership in org3
        assert client.post("/api/v1/enterprise/orgs/switch", json={"org_id": org3}, headers=admin_h).status_code == 403

        # 4 & 9. ANALYST switching between org1 (ANALYST) and org2 (VIEWER) updates effective role & permissions
        sw_an1 = client.post("/api/v1/enterprise/orgs/switch", json={"org_id": org1}, headers=analyst_h)
        assert sw_an1.status_code == 200
        assert sw_an1.json()["role_name"] == "ANALYST"
        # Create a hunt in org1 as ANALYST
        hunt1 = client.post(
            "/api/v1/hunting/hunts",
            json={"hunt_type": "ioc", "query_spec": {"indicator": "198.51.100.42"}},
            headers={**analyst_h, "X-Organization-ID": org1},
        )
        assert hunt1.status_code == 200
        hunt1_id = hunt1.json()["hunt_id"]

        # Switch analyst to org2 where role is VIEWER
        sw_an2 = client.post("/api/v1/enterprise/orgs/switch", json={"org_id": org2}, headers=analyst_h)
        assert sw_an2.status_code == 200
        assert sw_an2.json()["role_name"] == "VIEWER"
        me_org2 = client.get("/api/v1/auth/me", headers={**analyst_h, "X-Organization-ID": org2})
        assert me_org2.status_code == 200
        assert me_org2.json()["tenant_id"] == org2
        assert me_org2.json()["roles"] == ["VIEWER"]

        # 12. Cross-tenant API access & downgraded role after switching to org2
        assert (
            client.post(
                "/api/v1/hunting/hunts",
                json={"hunt_type": "ioc", "query_spec": {"indicator": "198.51.100.42"}},
                headers={**analyst_h, "X-Organization-ID": org2},
            ).status_code
            == 403
        )
        assert (
            client.post(
                f"/api/v1/hunting/hunts/{hunt1_id}/execute",
                headers={**analyst_h, "X-Organization-ID": org2},
            ).status_code
            == 403
        )

        # 5. VIEWER restrictions in Workspace Settings / Org APIs
        assert (
            client.post(
                "/api/v1/enterprise/orgs",
                json={"slug": f"s91-bad-{s}", "name": "Blocked"},
                headers={**viewer_h, "X-Organization-ID": org1},
            ).status_code
            == 403
        )
        assert (
            client.get(
                f"/api/v1/enterprise/orgs/{org1}/members",
                headers={**viewer_h, "X-Organization-ID": org1},
            ).status_code
            == 403
        )

        # 6 & 7. Suspended & Revoked memberships rejected on switch & APIs
        _set_membership_status(org1, susp_u, "SUSPENDED")
        assert client.post("/api/v1/enterprise/orgs/switch", json={"org_id": org1}, headers=susp_h).status_code == 403
        assert client.get("/api/v1/auth/me", headers={**susp_h, "X-Organization-ID": org1}).status_code == 403

        _set_membership_status(org1, rev_u, "REMOVED")
        assert client.post("/api/v1/enterprise/orgs/switch", json={"org_id": org1}, headers=rev_h).status_code == 403
        assert client.get("/api/v1/auth/me", headers={**rev_h, "X-Organization-ID": org1}).status_code == 403

        # 8 & 11. Nonexistent/forged org ID fails cleanly
        assert (
            client.post(
                "/api/v1/enterprise/orgs/switch", json={"org_id": "nonexistent-org"}, headers=analyst_h
            ).status_code
            == 403
        )

        # 10. WebSocket reconnection with authorized org_id & rejection on unauthorized org_id
        tok = analyst_h["Authorization"].split(" ", 1)[1]
        with client.websocket_connect(f"/ws/v1/experiments/exp-live?token={tok}&org_id={org1}") as ws1:
            assert ws1 is not None
        with client.websocket_connect(f"/ws/v1/experiments/exp-live?token={tok}&org_id={org2}") as ws2:
            assert ws2 is not None
        with pytest.raises((WebSocketDisconnect, Exception)):
            with client.websocket_connect(f"/ws/v1/experiments/exp-live?token={tok}&org_id={org3}") as ws3:
                ws3.receive_text()

        # Verify audit event persisted for ORGANIZATION_SWITCHED
        db = SessionLocal()
        try:
            ev = (
                db.query(EnterpriseAuditEvent)
                .filter_by(tenant_id=org1, action="ORGANIZATION_SWITCHED", actor_username=analyst)
                .first()
            )
            assert ev is not None
        finally:
            db.close()
