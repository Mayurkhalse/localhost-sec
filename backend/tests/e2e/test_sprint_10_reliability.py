"""
Sprint 10 Production Hardening, Observability & Reliability Tests:
Verifies observability metrics, detailed health (PostgreSQL pool, Redis, Neo4j, Docker,
AI provider, WebSockets, workers), strict PostgreSQL mode, concurrent multi-tenant safety,
duplicate approval rejection, and Neo4j outage/recovery fallback.
"""

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from backend.app.auth.security import ensure_user_with_role
from backend.app.main import app
from backend.app.threat_hunting.attack_graph import AttackGraphQuery, attack_graph_service
from backend.db.models import SecurityIncident
from backend.db.postgres import SessionLocal, get_db


def _login(client: TestClient, username: str, role: str) -> dict[str, str]:
    db = next(get_db())
    try:
        ensure_user_with_role(db, username, f"{username}@bastionx.local", "Sprint10Pass!1", role)
    finally:
        db.close()
    res = client.post("/api/v1/auth/login", json={"username": username, "password": "Sprint10Pass!1"})
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


@pytest.mark.e2e
@pytest.mark.integration
def test_sprint_10_observability_health_and_correlation_id():
    s = uuid.uuid4().hex[:6]
    with TestClient(app) as client:
        adm_h = _login(client, f"s10_adm_{s}", "ADMIN")

        # Unauthenticated observability metrics blocked
        assert client.get("/api/v1/observability/metrics").status_code == 401

        # Detailed health exposes all required infrastructure components without secrets
        hd = client.get("/api/v1/health/detailed", headers={**adm_h, "X-Correlation-ID": f"s10-corr-{s}"})
        assert hd.status_code == 200
        assert hd.headers.get("X-Correlation-ID") == f"s10-corr-{s}"
        body = hd.json()
        for key in ("database", "redis", "neo4j", "docker", "workers", "ai_provider", "websocket"):
            assert key in body
        assert body["database"]["connected"] is True
        assert "pool" in body["database"]
        assert "password" not in str(body).lower()

        # Observability metrics returns p50/p95/p99 and request counts
        om = client.get("/api/v1/observability/metrics", headers=adm_h)
        assert om.status_code == 200
        m = om.json()
        assert m["requests_total"] >= 1
        assert "p50" in m["latency_ms"] and "p95" in m["latency_ms"] and "p99" in m["latency_ms"]


@pytest.mark.e2e
@pytest.mark.integration
def test_sprint_10_concurrent_multi_tenant_isolation_and_duplicate_approval_safety():
    s = uuid.uuid4().hex[:6]
    org_a, org_b = f"s10-a-{s}", f"s10-b-{s}"
    with TestClient(app) as client:
        adm_h = _login(client, f"s10_cadm_{s}", "ADMIN")
        op_a = f"s10_opa_{s}"
        op_b = f"s10_opb_{s}"
        opa_h = _login(client, op_a, "SECURITY_OPERATOR")
        opb_h = _login(client, op_b, "SECURITY_OPERATOR")

        for slug in (org_a, org_b):
            assert (
                client.post("/api/v1/enterprise/orgs", json={"slug": slug, "name": slug}, headers=adm_h).status_code
                == 200
            )
        assert (
            client.post(
                f"/api/v1/enterprise/orgs/{org_a}/members",
                json={"username": op_a, "role_name": "SECURITY_OPERATOR"},
                headers=adm_h,
            ).status_code
            == 200
        )
        assert (
            client.post(
                f"/api/v1/enterprise/orgs/{org_b}/members",
                json={"username": op_b, "role_name": "SECURITY_OPERATOR"},
                headers=adm_h,
            ).status_code
            == 200
        )

        db = SessionLocal()
        try:
            inc = SecurityIncident(
                correlation_key=f"{org_a}:198.51.100.90:{s}",
                source_id="198.51.100.90",
                target_service="app_api",
                technique_id="T1190",
                severity="HIGH",
                status="OPEN",
                detection_count=1,
                summary="Sprint 10 concurrency incident",
            )
            db.add(inc)
            db.commit()
            db.refresh(inc)
            inc_id = str(inc.incident_id)
        finally:
            db.close()

        prop = client.post(
            "/api/v1/aegis/defense/propose",
            json={"action": [1, 0, 0, 0, 0, 0, 0, 0], "incident_id": inc_id, "require_human_approval": True},
            headers={**opa_h, "X-Organization-ID": org_a},
        )
        assert prop.status_code == 200
        app_id = prop.json()["approval_id"]

        # Concurrent duplicate approval attempts by Org A & cross-tenant attempts by Org B
        def _approve_a(_: int) -> int:
            return client.post(
                f"/api/v1/approvals/{app_id}/approve",
                json={"note": "concurrent"},
                headers={**opa_h, "X-Organization-ID": org_a},
            ).status_code

        def _probe_b(_: int) -> int:
            return client.get(
                f"/api/v1/approvals/{app_id}",
                headers={**opb_h, "X-Organization-ID": org_b},
            ).status_code

        with ThreadPoolExecutor(max_workers=6) as pool:
            a_codes = list(pool.map(_approve_a, range(4)))
            b_codes = list(pool.map(_probe_b, range(4)))

        # Exactly one 200 approval succeeds; duplicates rejected; all cross-tenant probes 403
        assert a_codes.count(200) == 1
        assert all(c in (200, 400, 409) for c in a_codes)
        assert all(c == 403 for c in b_codes)


@pytest.mark.e2e
@pytest.mark.integration
def test_sprint_10_neo4j_outage_fallback_and_recovery(monkeypatch: pytest.MonkeyPatch):
    s = uuid.uuid4().hex[:6]
    scope = f"s10-rec-{s}"
    db = SessionLocal()
    try:
        inc = SecurityIncident(
            correlation_key=f"{scope}:198.51.100.99:{s}",
            source_id="198.51.100.99",
            target_service="auth_service",
            technique_id="T1110",
            severity="HIGH",
            status="OPEN",
            detection_count=1,
            summary="Recovery test incident",
        )
        db.add(inc)
        db.commit()
        db.refresh(inc)
        inc_id = str(inc.incident_id)

        # Simulate outage -> degraded PostgreSQL fallback
        orig_drv = attack_graph_service._get_sync_neo4j_driver
        monkeypatch.setattr(attack_graph_service, "_get_sync_neo4j_driver", lambda: None)
        outage = attack_graph_service.build_graph(db, AttackGraphQuery(scope_id=scope, incident_id=inc_id))
        assert outage.degraded is True
        assert outage.neo4j_backed is False

        # Restore Neo4j driver -> graph reconstructs idempotently (live Neo4j if running, else PG fallback)
        monkeypatch.setattr(attack_graph_service, "_get_sync_neo4j_driver", orig_drv)
        recovered = attack_graph_service.build_graph(db, AttackGraphQuery(scope_id=scope, incident_id=inc_id))
        assert len(recovered.nodes) == len(outage.nodes) and len(recovered.nodes) > 0
        assert len(recovered.edges) == len(outage.edges)
        probe_drv = orig_drv()
        if probe_drv is not None:
            if hasattr(probe_drv, "close"):
                probe_drv.close()
            assert recovered.degraded is False
            assert recovered.neo4j_backed is True
        else:
            assert recovered.degraded is True
    finally:
        attack_graph_service.cleanup_scope(scope)
        db.close()
