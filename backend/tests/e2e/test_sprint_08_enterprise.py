"""
Sprint 08 Enterprise Multi-Tenant Security, Durable Audit, Collaboration,
Retention & Adversarial E2E Tests (Workflows A-F).
"""

import uuid

import pytest
from fastapi.testclient import TestClient

from backend.app.auth.security import ensure_user_with_role
from backend.app.main import app
from backend.db.models import EnterpriseAuditEvent, HuntRecord
from backend.db.postgres import SessionLocal, get_db


def _login_user(client: TestClient, username: str, role: str) -> dict[str, str]:
    db = next(get_db())
    try:
        ensure_user_with_role(db, username, f"{username}@bastionx.local", "Sprint08Pass!1", role)
    finally:
        db.close()
    res = client.post("/api/v1/auth/login", json={"username": username, "password": "Sprint08Pass!1"})
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


@pytest.mark.e2e
@pytest.mark.integration
def test_sprint_08_enterprise_workflows_a_through_f():
    suffix = uuid.uuid4().hex[:6]
    org_a = f"org-alpha-{suffix}"
    org_b = f"org-beta-{suffix}"

    with TestClient(app) as client:
        admin_h = _login_user(client, f"s8_admin_{suffix}", "ADMIN")
        analyst_a_u = f"s8_analyst_a_{suffix}"
        analyst_b_u = f"s8_analyst_b_{suffix}"
        viewer_u = f"s8_viewer_{suffix}"
        op_u = f"s8_op_{suffix}"

        analyst_a_tok = _login_user(client, analyst_a_u, "ANALYST")
        analyst_b_tok = _login_user(client, analyst_b_u, "ANALYST")
        viewer_tok = _login_user(client, viewer_u, "VIEWER")
        op_tok = _login_user(client, op_u, "SECURITY_OPERATOR")

        # Workflow A: Organization Administration + RBAC
        assert (
            client.post(
                "/api/v1/enterprise/orgs", json={"slug": org_a, "name": "Org Alpha"}, headers=analyst_a_tok
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/v1/enterprise/orgs", json={"slug": org_a, "name": "Org Alpha"}, headers=admin_h
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/api/v1/enterprise/orgs", json={"slug": org_b, "name": "Org Beta"}, headers=admin_h
            ).status_code
            == 200
        )

        assert (
            client.post(
                f"/api/v1/enterprise/orgs/{org_a}/members",
                json={"username": analyst_a_u, "role_name": "ANALYST"},
                headers=admin_h,
            ).status_code
            == 200
        )
        assert (
            client.post(
                f"/api/v1/enterprise/orgs/{org_a}/members",
                json={"username": op_u, "role_name": "SECURITY_OPERATOR"},
                headers=admin_h,
            ).status_code
            == 200
        )
        assert (
            client.post(
                f"/api/v1/enterprise/orgs/{org_b}/members",
                json={"username": analyst_b_u, "role_name": "ANALYST"},
                headers=admin_h,
            ).status_code
            == 200
        )
        assert (
            client.post(
                f"/api/v1/enterprise/orgs/{org_b}/members",
                json={"username": viewer_u, "role_name": "VIEWER"},
                headers=admin_h,
            ).status_code
            == 200
        )

        # Invalid/unauthorized X-Organization-ID fails closed (403)
        assert (
            client.get(
                "/api/v1/hunting/hunts",
                headers={**analyst_a_tok, "X-Organization-ID": org_b},
            ).status_code
            == 403
        )

        # Workflow B: Cross-Tenant Isolation across hunts, graphs, investigations, members, audit
        hunt_a = client.post(
            "/api/v1/hunting/hunts",
            json={"hunt_type": "ioc", "query_spec": {"indicator": "198.51.100.42"}},
            headers=analyst_a_tok,
        )
        assert hunt_a.status_code == 200
        hunt_a_id = hunt_a.json()["hunt_id"]
        assert hunt_a.json()["scope_id"] == org_a

        # Client-supplied scope_id for org_b rejected (403)
        assert (
            client.post(
                "/api/v1/hunting/hunts",
                json={"hunt_type": "ioc", "query_spec": {"indicator": "198.51.100.42"}, "scope_id": org_b},
                headers=analyst_a_tok,
            ).status_code
            == 403
        )
        # Tenant B cannot read Tenant A's hunt
        assert client.get(f"/api/v1/hunting/hunts/{hunt_a_id}", headers=analyst_b_tok).status_code == 403
        assert client.get(f"/api/v1/enterprise/orgs/{org_a}/members", headers=analyst_b_tok).status_code == 403

        inv_a = client.post(
            "/api/v1/investigations",
            json={"title": f"Alpha Inv {suffix}", "target_entity": "app_api", "include_ai": False},
            headers=analyst_a_tok,
        )
        assert inv_a.status_code == 200
        inv_a_id = inv_a.json()["investigation_id"]
        assert client.get(f"/api/v1/investigations/{inv_a_id}", headers=analyst_b_tok).status_code == 403
        assert (
            client.post(
                f"/api/v1/investigations/{inv_a_id}/collaborate",
                json={"note": "Cross-tenant tamper"},
                headers=analyst_b_tok,
            ).status_code
            == 403
        )

        # Workflow C: Investigation Collaboration
        collab = client.post(
            f"/api/v1/investigations/{inv_a_id}/collaborate",
            json={
                "owner_username": op_u,
                "assigned_analysts": [analyst_a_u],
                "priority": "HIGH",
                "note": "Verified malicious IOC 198.51.100.42",
                "status": "CLOSED",
                "resolution_note": "Contained",
            },
            headers=analyst_a_tok,
        )
        assert collab.status_code == 200
        assert collab.json()["status"] == "CLOSED"
        assert collab.json()["priority"] == "HIGH"
        assert len(collab.json()["internal_notes"]) == 1

        # Workflow D: Durable Rule Audit across fresh DB session
        assert (
            client.post(
                "/api/v1/intelligence/rules/AEGIS-RULE-T1078/toggle",
                json={"enabled": True},
                headers=viewer_tok,
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/v1/intelligence/rules/AEGIS-RULE-T1078/toggle",
                json={"enabled": True},
                headers=op_tok,
            ).status_code
            == 200
        )

        # Workflow E: Governed Defense (ANALYST denied approval, OPERATOR approves)
        rec = client.post(
            "/api/v1/aegis/adaptive-defense/recommend",
            json={"investigation_id": inv_a_id, "submit_for_approval": True},
            headers=analyst_a_tok,
        )
        assert rec.status_code == 200
        app_id = rec.json()["approval_id"]
        assert (
            client.post(f"/api/v1/approvals/{app_id}/approve", json={"reason": "no"}, headers=analyst_a_tok).status_code
            == 403
        )
        assert (
            client.post(f"/api/v1/approvals/{app_id}/approve", json={"reason": "ok"}, headers=op_tok).status_code == 200
        )

        # Workflow F: Scoped Retention (Legal Hold & No Cross-Tenant Deletion)
        assert (
            client.post(
                "/api/v1/enterprise/retention/policies",
                json={"resource_type": "hunts", "retention_days": 1, "legal_hold": True, "enabled": True},
                headers=analyst_a_tok,
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/v1/enterprise/retention/policies",
                json={"resource_type": "hunts", "retention_days": 1, "legal_hold": True, "enabled": True},
                headers=admin_h,
            ).status_code
            == 200
        )
        dry = client.post(
            "/api/v1/enterprise/retention/execute",
            json={"dry_run": True, "batch_limit": 50},
            headers={**admin_h, "X-Organization-ID": org_a},
        )
        # Admin is not a member of org_a unless added; add admin_h to org_a or test via org_a policy
        if dry.status_code == 403:
            client.post(
                f"/api/v1/enterprise/orgs/{org_a}/members",
                json={"username": f"s8_admin_{suffix}", "role_name": "ADMIN"},
                headers=admin_h,
            )
            pol_a = client.post(
                "/api/v1/enterprise/retention/policies",
                json={"resource_type": "hunts", "retention_days": 1, "legal_hold": True, "enabled": True},
                headers={**admin_h, "X-Organization-ID": org_a},
            )
            assert pol_a.status_code == 200
            dry = client.post(
                "/api/v1/enterprise/retention/execute",
                json={"dry_run": False, "batch_limit": 50},
                headers={**admin_h, "X-Organization-ID": org_a},
            )
        assert dry.status_code == 200
        assert dry.json()["results"]["hunts"]["skipped"] == "LEGAL_HOLD"

    # Fresh SessionLocal reload verifies durable audit survived
    fresh_db = SessionLocal()
    try:
        rule_audits = (
            fresh_db.query(EnterpriseAuditEvent).filter_by(tenant_id=org_a, action="DETECTION_RULE_TOGGLED").all()
        )
        assert len(rule_audits) >= 1
        assert fresh_db.query(HuntRecord).filter_by(hunt_id=uuid.UUID(hunt_a_id)).first() is not None
    finally:
        fresh_db.close()
