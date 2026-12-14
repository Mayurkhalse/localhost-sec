"""
Sprint 08.2 Final Enterprise Security Closure & Acceptance Tests:
Independently verifies all 12 Sprint 08.2 security boundaries against live PostgreSQL,
Redis, Neo4j, FastAPI WebSockets, RBAC, and Defense Execution.
"""

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from backend.app.auth.security import ROLE_PERMISSIONS, ensure_user_with_role
from backend.app.enterprise.audit_service import audit_service
from backend.app.enterprise.retention_service import retention_service
from backend.app.intelligence.service import intel_service
from backend.app.threat_hunting.attack_graph import AttackGraphQuery, attack_graph_service
from backend.app.main import app
from backend.db.models import (
    CyberRange,
    EnterpriseAuditEvent,
    SecurityIncident,
    HuntRecord,
)
from backend.db.postgres import SessionLocal, get_db


def _login(client: TestClient, username: str, role: str) -> dict[str, str]:
    db = next(get_db())
    try:
        ensure_user_with_role(db, username, f"{username}@bastionx.local", "Sprint082Pass!1", role)
    finally:
        db.close()
    res = client.post("/api/v1/auth/login", json={"username": username, "password": "Sprint082Pass!1"})
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _setup_three_orgs(client: TestClient, prefix: str) -> dict[str, object]:
    org_a, org_b, org_c = f"{prefix}-orga", f"{prefix}-orgb", f"{prefix}-orgc"
    admin_h = _login(client, f"{prefix}_admin", "ADMIN")
    u_a = f"{prefix}_ua"
    u_b = f"{prefix}_ub"
    u_c = f"{prefix}_uc"
    u_op_b = f"{prefix}_opb"
    ua_h = _login(client, u_a, "SECURITY_OPERATOR")
    ub_h = _login(client, u_b, "ANALYST")
    uc_h = _login(client, u_c, "VIEWER")
    opb_h = _login(client, u_op_b, "SECURITY_OPERATOR")

    for slug, name in ((org_a, "Org A"), (org_b, "Org B"), (org_c, "Org C")):
        assert (
            client.post("/api/v1/enterprise/orgs", json={"slug": slug, "name": name}, headers=admin_h).status_code
            == 200
        )

    for slug, uname, role in (
        (org_a, u_a, "SECURITY_OPERATOR"),
        (org_b, u_b, "ANALYST"),
        (org_b, u_op_b, "SECURITY_OPERATOR"),
        (org_c, u_c, "VIEWER"),
    ):
        assert (
            client.post(
                f"/api/v1/enterprise/orgs/{slug}/members",
                json={"username": uname, "role_name": role},
                headers=admin_h,
            ).status_code
            == 200
        )

    return {
        "org_a": org_a,
        "org_b": org_b,
        "org_c": org_c,
        "admin_h": admin_h,
        "ua": u_a,
        "ub": u_b,
        "uc": u_c,
        "opb": u_op_b,
        "ua_h": ua_h,
        "ub_h": ub_h,
        "uc_h": uc_h,
        "opb_h": opb_h,
    }


def _seed_incident(scope: str, source_ip: str, target: str) -> str:
    db = SessionLocal()
    try:
        inc = SecurityIncident(
            source_id=source_ip,
            correlation_key=f"{scope}:{source_ip}:{uuid.uuid4().hex[:6]}",
            target_service=target,
            technique_id="T1190",
            severity="HIGH",
            status="OPEN",
            detection_count=2,
            summary=f"Scoped incident targeting {target} for {scope}",
        )
        db.add(inc)
        db.commit()
        db.refresh(inc)
        return str(inc.incident_id)
    finally:
        db.close()


@pytest.mark.e2e
@pytest.mark.integration
def test_sprint_08_2_neo4j_cross_tenant_graph_isolation():
    s = uuid.uuid4().hex[:6]
    with TestClient(app) as client:
        ctx = _setup_three_orgs(client, f"s82g-{s}")
        org_a, org_b = str(ctx["org_a"]), str(ctx["org_b"])
        ua_h, ub_h = ctx["ua_h"], ctx["ub_h"]  # type: ignore[assignment]

        inc_a = _seed_incident(org_a, f"198.51.100.{int(s[:2], 16) % 200 + 10}", "web-org-a")
        inc_b = _seed_incident(org_b, f"203.0.113.{int(s[2:4], 16) % 200 + 10}", "db-org-b")

        try:
            g_a = client.post(
                "/api/v1/attack-graph/build",
                json={"scope_id": org_a, "incident_id": inc_a},
                headers={**ua_h, "X-Organization-ID": org_a},
            )
            assert g_a.status_code == 200
            ga_data = g_a.json()
            assert any("web-org-a" in n["label"] for n in ga_data["nodes"])
            assert not any("db-org-b" in n["label"] for n in ga_data["nodes"])

            # Idempotent re-ingestion must not multiply paths or cross scopes
            g_a2 = client.post(
                "/api/v1/attack-graph/build",
                json={"scope_id": org_a, "incident_id": inc_a},
                headers={**ua_h, "X-Organization-ID": org_a},
            )
            assert g_a2.status_code == 200
            assert len(g_a2.json()["nodes"]) == len(ga_data["nodes"])

            # Cross-tenant client-supplied scope_id override -> 403
            forged = client.post(
                "/api/v1/attack-graph/build",
                json={"scope_id": org_a, "incident_id": inc_a},
                headers={**ub_h, "X-Organization-ID": org_b},
            )
            assert forged.status_code == 403

            # Cross-tenant incident_id lookup with own scope -> 403
            cross_inc = client.post(
                "/api/v1/attack-graph/build",
                json={"scope_id": org_b, "incident_id": inc_a},
                headers={**ub_h, "X-Organization-ID": org_b},
            )
            assert cross_inc.status_code == 403

            # cleanup_scope() rejects unsafe default/empty/wildcard scopes and preserves org_b
            with pytest.raises(ValueError):
                attack_graph_service.cleanup_scope("default")
            with pytest.raises(ValueError):
                attack_graph_service.cleanup_scope("*")

            g_b = client.post(
                "/api/v1/attack-graph/build",
                json={"scope_id": org_b, "incident_id": inc_b},
                headers={**ub_h, "X-Organization-ID": org_b},
            )
            assert g_b.status_code == 200

            attack_graph_service.cleanup_scope(org_a)
            db = SessionLocal()
            try:
                b_after = attack_graph_service.build_graph(db, AttackGraphQuery(scope_id=org_b, incident_id=inc_b))
                assert any("db-org-b" in n.label for n in b_after.nodes)
            finally:
                db.close()
        finally:
            attack_graph_service.cleanup_scope(org_a)
            attack_graph_service.cleanup_scope(org_b)


@pytest.mark.e2e
@pytest.mark.integration
def test_sprint_08_2_postgresql_fallback_graph_isolation(monkeypatch: pytest.MonkeyPatch):
    s = uuid.uuid4().hex[:6]
    org_a, org_b = f"s82pg-a-{s}", f"s82pg-b-{s}"
    inc_a = _seed_incident(org_a, "198.51.100.71", "pg-only-a")
    _seed_incident(org_b, "203.0.113.72", "pg-only-b")

    monkeypatch.setattr(attack_graph_service, "_get_sync_neo4j_driver", lambda: None)
    db = SessionLocal()
    try:
        res_a = attack_graph_service.build_graph(db, AttackGraphQuery(scope_id=org_a))
        assert res_a.degraded is True
        assert res_a.neo4j_backed is False
        assert "PostgreSQL" in res_a.detail
        assert any("pg-only-a" in n.label for n in res_a.nodes)
        assert not any("pg-only-b" in n.label for n in res_a.nodes)

        cross = attack_graph_service.build_graph(db, AttackGraphQuery(scope_id=org_b, incident_id=inc_a))
        assert cross.nodes == []
        assert cross.edges == []
    finally:
        db.close()


@pytest.mark.e2e
@pytest.mark.integration
def test_sprint_08_2_defense_approval_cross_tenant_isolation():
    s = uuid.uuid4().hex[:6]
    with TestClient(app) as client:
        ctx = _setup_three_orgs(client, f"s82ap-{s}")
        org_a, org_b = str(ctx["org_a"]), str(ctx["org_b"])
        ua_h, opb_h = ctx["ua_h"], ctx["opb_h"]  # type: ignore[assignment]

        inc_a = _seed_incident(org_a, "198.51.100.81", "app-org-a")
        prop = client.post(
            "/api/v1/aegis/defense/propose",
            json={
                "action": [1, 0, 0, 0, 0, 0, 0, 0],
                "incident_id": inc_a,
                "require_human_approval": True,
                "current_state": {"tier": 0},
            },
            headers={**ua_h, "X-Organization-ID": org_a},
        )
        assert prop.status_code == 200
        app_id = prop.json()["approval_id"]
        assert app_id

        # Org B operator cannot see Org A's pending approval in list, nor inspect/approve/reject/audit it
        pend_b = client.get("/api/v1/approvals/pending", headers={**opb_h, "X-Organization-ID": org_b})
        assert pend_b.status_code == 200
        assert all(row["approval_id"] != app_id for row in pend_b.json())

        for method, path, body in (
            ("GET", f"/api/v1/approvals/{app_id}", None),
            ("POST", f"/api/v1/approvals/{app_id}/approve", {"note": "hijack"}),
            ("POST", f"/api/v1/approvals/{app_id}/reject", {"note": "hijack"}),
            ("GET", f"/api/v1/approvals/{app_id}/audit", None),
        ):
            resp = client.request(method, path, json=body, headers={**opb_h, "X-Organization-ID": org_b})
            assert resp.status_code == 403

        # Org A operator can approve its own pending item
        ok = client.post(
            f"/api/v1/approvals/{app_id}/approve",
            json={"note": "authorized org A approval"},
            headers={**ua_h, "X-Organization-ID": org_a},
        )
        assert ok.status_code == 200
        assert ok.json()["status"] in ("APPROVED", "EXECUTED")


@pytest.mark.e2e
@pytest.mark.integration
def test_sprint_08_2_defense_execution_cross_tenant_isolation():
    s = uuid.uuid4().hex[:6]
    with TestClient(app) as client:
        ctx = _setup_three_orgs(client, f"s82ex-{s}")
        org_a, org_b = str(ctx["org_a"]), str(ctx["org_b"])
        ua_h, opb_h = ctx["ua_h"], ctx["opb_h"]  # type: ignore[assignment]

        # Seed a cyber-range owned by Org A user
        db = SessionLocal()
        try:
            from backend.db.models import User

            ua_user = db.query(User).filter(User.username == str(ctx["ua"])).first()
            assert ua_user is not None
            rng_uuid = uuid.uuid4()
            rng_id = str(rng_uuid)
            db.add(
                CyberRange(
                    range_id=rng_uuid,
                    name="Org A Isolated Range",
                    scenario_name="black_sky",
                    state="RUNNING",
                    network_name=f"net-{s}",
                    created_by=ua_user.user_id,
                    topology={"nodes": ["web-a"]},
                )
            )
            db.commit()
        finally:
            db.close()

        # Org B operator cannot inspect, start, stop, or delete Org A's cyber-range
        for method, path in (
            ("GET", f"/api/v1/cyber-range/{rng_id}"),
            ("GET", f"/api/v1/cyber-range/{rng_id}/topology"),
            ("GET", f"/api/v1/cyber-range/{rng_id}/containers"),
            ("POST", f"/api/v1/cyber-range/{rng_id}/start"),
            ("POST", f"/api/v1/cyber-range/{rng_id}/stop"),
            ("DELETE", f"/api/v1/cyber-range/{rng_id}"),
        ):
            resp = client.request(method, path, headers={**opb_h, "X-Organization-ID": org_b})
            assert resp.status_code == 403

        # Org A operator retains access
        own_get = client.get(f"/api/v1/cyber-range/{rng_id}", headers={**ua_h, "X-Organization-ID": org_a})
        assert own_get.status_code == 200


@pytest.mark.e2e
@pytest.mark.integration
def test_sprint_08_2_redis_cache_cross_tenant_isolation():
    s = uuid.uuid4().hex[:6]
    org_a, org_b = f"s82ca-a-{s}", f"s82ca-b-{s}"
    ind = "198.51.100.42"

    r_a = intel_service.lookup(ind, "ip", scope=org_a)
    assert r_a.reputation == "malicious"
    assert intel_service.cache.get(ind, "ip", scope=org_a) is not None
    assert intel_service.cache.get(ind, "ip", scope=org_b) is None


@pytest.mark.e2e
@pytest.mark.integration
def test_sprint_08_2_audit_transaction_atomicity_and_rollback():
    s = uuid.uuid4().hex[:6]
    tenant = f"s82au-{s}"
    res_id = f"res-{s}"
    db = SessionLocal()
    try:
        audit_service.record_event(
            db,
            tenant_id=tenant,
            actor_username="tester",
            action="TX_ATOMIC_TEST",
            resource_type="test",
            resource_id=res_id,
            commit=False,
        )
        db.rollback()
        rows = db.query(EnterpriseAuditEvent).filter(EnterpriseAuditEvent.resource_id == res_id).all()
        assert rows == []
    finally:
        db.close()


@pytest.mark.e2e
@pytest.mark.integration
def test_sprint_08_2_audit_restart_persistence_and_integrity():
    s = uuid.uuid4().hex[:6]
    tenant = f"s82au-p-{s}"
    res_id = f"res-p-{s}"

    db1 = SessionLocal()
    try:
        ev_id = audit_service.record_event(
            db1,
            tenant_id=tenant,
            actor_username="auditor",
            action="PERSIST_CHECK",
            resource_type="policy",
            resource_id=res_id,
            after_state={"api_key": "SECRET_SHOULD_REDACT", "status": "ACTIVE"},
        )
    finally:
        db1.close()

    # Fresh session simulates process restart reading from PostgreSQL
    db2 = SessionLocal()
    try:
        events = audit_service.list_events(db2, tenant_id=tenant, action="PERSIST_CHECK", limit=10)
        assert len(events) == 1
        assert events[0]["event_id"] == ev_id
        assert events[0]["after_state"]["api_key"] == "[REDACTED]"
    finally:
        db2.close()


@pytest.mark.e2e
@pytest.mark.integration
def test_sprint_08_2_retention_legal_hold_and_bounds():
    s = uuid.uuid4().hex[:6]
    tenant = f"s82ret-{s}"
    db = SessionLocal()
    try:
        old_ts = datetime.now(timezone.utc) - timedelta(days=45)
        hunt = HuntRecord(
            hunt_id=uuid.uuid4(),
            hunt_type="ioc",
            scope_id=tenant,
            initiated_by="admin",
            status="COMPLETED",
            created_at=old_ts,
        )
        db.add(hunt)
        db.commit()

        # Enable legal hold -> dry_run & live execution must delete 0 records
        retention_service.upsert_policy(
            db,
            tenant_id=tenant,
            resource_type="hunts",
            retention_days=7,
            legal_hold=True,
            enabled=True,
            actor_username="admin",
        )
        held = retention_service.execute_retention(db, tenant_id=tenant, actor_username="admin", dry_run=False)
        assert held["results"]["hunts"]["deleted"] == 0
        assert held["results"]["hunts"]["skipped"] == "LEGAL_HOLD"

        # Release legal hold -> bounded purge removes expired tenant hunt only
        retention_service.upsert_policy(
            db,
            tenant_id=tenant,
            resource_type="hunts",
            retention_days=7,
            legal_hold=False,
            enabled=True,
            actor_username="admin",
        )
        purged = retention_service.execute_retention(
            db, tenant_id=tenant, actor_username="admin", dry_run=False, batch_limit=50
        )
        assert purged["results"]["hunts"]["deleted"] >= 1
    finally:
        db.close()


@pytest.mark.e2e
@pytest.mark.integration
def test_sprint_08_2_retention_concurrent_execution_safety():
    s = uuid.uuid4().hex[:6]
    tenant = f"s82rc-{s}"
    db = SessionLocal()
    try:
        old_ts = datetime.now(timezone.utc) - timedelta(days=30)
        for i in range(6):
            db.add(
                HuntRecord(
                    hunt_id=uuid.uuid4(),
                    hunt_type="ioc",
                    scope_id=tenant,
                    initiated_by="admin",
                    status="COMPLETED",
                    created_at=old_ts,
                )
            )
        db.commit()
        retention_service.upsert_policy(
            db,
            tenant_id=tenant,
            resource_type="hunts",
            retention_days=7,
            legal_hold=False,
            enabled=True,
            actor_username="admin",
        )
    finally:
        db.close()

    def _run_purge() -> int:
        s_db = SessionLocal()
        try:
            out = retention_service.execute_retention(
                s_db, tenant_id=tenant, actor_username="admin", dry_run=False, batch_limit=10
            )
            return int(out["results"]["hunts"]["deleted"])
        finally:
            s_db.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_run_purge)
        f2 = pool.submit(_run_purge)
        total_deleted = f1.result() + f2.result()

    assert total_deleted == 6


@pytest.mark.e2e
@pytest.mark.integration
def test_sprint_08_2_websocket_revocation_and_tenant_isolation():
    s = uuid.uuid4().hex[:6]
    with TestClient(app) as client:
        ctx = _setup_three_orgs(client, f"s82ws-{s}")
        org_a, org_b = str(ctx["org_a"]), str(ctx["org_b"])
        ua_token = str(ctx["ua_h"]["Authorization"]).split(" ", 1)[1]  # type: ignore[index]

        # Valid tenant WebSocket connects
        with client.websocket_connect(f"/ws/v1/platform/events?token={ua_token}&org_id={org_a}") as ws:
            ws.send_text("ping")
            assert ws.receive_text()

        # Forged cross-tenant org_id rejected
        with pytest.raises((WebSocketDisconnect, Exception)):
            with client.websocket_connect(f"/api/v1/ws/telemetry?token={ua_token}&org_id={org_b}") as ws:
                ws.receive_text()
        with pytest.raises((WebSocketDisconnect, Exception)):
            with client.websocket_connect(f"/ws/v1/platform/events?token={ua_token}&org_id={org_b}") as ws:
                ws.receive_text()

        # Revoke membership -> stale token rejected
        from backend.db.models import Organization, OrganizationMembership

        db = SessionLocal()
        try:
            org_row = db.query(Organization).filter_by(slug=org_a).first()
            assert org_row is not None
            for m in db.query(OrganizationMembership).filter_by(org_id=org_row.org_id).all():
                m.status = "REMOVED"
            db.commit()
        finally:
            db.close()

        with pytest.raises((WebSocketDisconnect, Exception)):
            with client.websocket_connect(f"/ws/v1/platform/events?token={ua_token}&org_id={org_a}") as ws:
                ws.receive_text()


@pytest.mark.e2e
@pytest.mark.integration
def test_sprint_08_2_rbac_permission_matrix_and_tenant_matrix():
    s = uuid.uuid4().hex[:6]
    with TestClient(app) as client:
        admin_h = _login(client, f"s82m_adm_{s}", "ADMIN")
        op_h = _login(client, f"s82m_op_{s}", "SECURITY_OPERATOR")
        an_h = _login(client, f"s82m_an_{s}", "ANALYST")
        vw_h = _login(client, f"s82m_vw_{s}", "VIEWER")

        # Verify role permission definitions
        assert "audit:view" in ROLE_PERMISSIONS["ADMIN"]
        assert "defense:approve" in ROLE_PERMISSIONS["SECURITY_OPERATOR"]
        assert "defense:approve" not in ROLE_PERMISSIONS["ANALYST"]
        assert "defense:propose" not in ROLE_PERMISSIONS["VIEWER"]

        # Negative & positive checks
        assert client.get("/api/v1/enterprise/audit", headers=vw_h).status_code == 403
        assert (
            client.post(
                "/api/v1/enterprise/retention/execute",
                json={"dry_run": True},
                headers=an_h,
            ).status_code
            == 403
        )
        assert client.get("/api/v1/enterprise/audit", headers=admin_h).status_code == 200

        assert (
            client.post(
                "/api/v1/hunting/hunts",
                json={"hunt_type": "ioc", "query_spec": {"indicator": "198.51.100.1"}},
                headers=vw_h,
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/v1/hunting/hunts",
                json={"hunt_type": "ioc", "query_spec": {"indicator": "198.51.100.1"}},
                headers=an_h,
            ).status_code
            == 200
        )
        assert client.get("/api/v1/approvals/pending", headers=op_h).status_code == 200


@pytest.mark.e2e
@pytest.mark.integration
def test_sprint_08_2_cross_domain_tenant_isolation_aegis_range_hunt_intel():
    s = uuid.uuid4().hex[:6]
    with TestClient(app) as client:
        ctx = _setup_three_orgs(client, f"s82cd-{s}")
        org_a, org_b, org_c = str(ctx["org_a"]), str(ctx["org_b"]), str(ctx["org_c"])
        ua_h, ub_h, uc_h = ctx["ua_h"], ctx["ub_h"], ctx["uc_h"]  # type: ignore[assignment]

        h_a = client.post(
            "/api/v1/hunting/hunts",
            json={"hunt_type": "ioc", "query_spec": {"indicator": "198.51.100.55"}},
            headers={**ua_h, "X-Organization-ID": org_a},
        )
        assert h_a.status_code == 200
        hunt_a_id = h_a.json()["hunt_id"]

        # Org B & Org C cannot execute or view Org A's hunt
        assert (
            client.post(
                f"/api/v1/hunting/hunts/{hunt_a_id}/execute",
                headers={**ub_h, "X-Organization-ID": org_b},
            ).status_code
            == 403
        )
        list_b = client.get("/api/v1/hunting/hunts", headers={**ub_h, "X-Organization-ID": org_b})
        assert list_b.status_code == 200
        assert all(row["hunt_id"] != hunt_a_id for row in list_b.json())

        # Org C VIEWER cannot switch into Org A or create investigations
        assert client.get("/api/v1/hunting/hunts", headers={**uc_h, "X-Organization-ID": org_a}).status_code == 403
        assert (
            client.post(
                "/api/v1/investigations",
                json={"title": "Unauthorized", "target_entity": "web-a"},
                headers={**uc_h, "X-Organization-ID": org_c},
            ).status_code
            == 403
        )
