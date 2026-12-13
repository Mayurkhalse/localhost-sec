"""
Sprint 06.1 End-to-End Assurance Scenarios (RBAC, Cross-Range Correlation Isolation,
Complete AEGIS -> Intel -> Domain C -> DDPS -> Human Approval Defense Boundary).
"""

import uuid
from datetime import datetime, timezone

from fastapi.testclient import TestClient

from backend.app.aegis.correlation_engine import correlation_engine
from backend.app.aegis.detection_engine import detection_engine
from backend.app.auth.security import ensure_user_with_role
from backend.app.main import app
from backend.db.postgres import get_db


def _register_and_login(client: TestClient, username: str, role: str) -> dict[str, str]:
    db = next(get_db())
    try:
        ensure_user_with_role(db, username, f"{username}@bastionx.local", "AssurancePassword!1", role)
    finally:
        db.close()
    tok = client.post("/api/v1/auth/login", json={"username": username, "password": "AssurancePassword!1"})
    assert tok.status_code == 200
    return {"Authorization": f"Bearer {tok.json()['access_token']}"}


def test_sprint_06_1_rbac_and_input_validation_on_intelligence_routes():
    with TestClient(app) as client:
        # Unauthenticated -> 401
        assert client.get("/api/v1/intelligence/lookup?indicator=198.51.100.42").status_code == 401
        assert (
            client.post("/api/v1/intelligence/rules/AEGIS-RULE-T1078/toggle", json={"enabled": True}).status_code == 401
        )

        viewer_hdr = _register_and_login(client, "s61_viewer", "VIEWER")
        analyst_hdr = _register_and_login(client, "s61_analyst", "ANALYST")
        op_hdr = _register_and_login(client, "s61_operator", "SECURITY_OPERATOR")

        # Viewer can read, denied on toggle & cache invalidation
        assert client.get("/api/v1/intelligence/lookup?indicator=198.51.100.42", headers=viewer_hdr).status_code == 200
        assert (
            client.post(
                "/api/v1/intelligence/rules/AEGIS-RULE-T1078/toggle", json={"enabled": False}, headers=viewer_hdr
            ).status_code
            == 403
        )
        assert (
            client.post("/api/v1/intelligence/cache/invalidate?indicator=198.51.100.42", headers=viewer_hdr).status_code
            == 403
        )

        # Analyst CANNOT modify protected rule configurations or invalidate cache
        assert (
            client.post(
                "/api/v1/intelligence/rules/AEGIS-RULE-T1078/toggle", json={"enabled": False}, headers=analyst_hdr
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/v1/intelligence/cache/invalidate?indicator=198.51.100.42", headers=analyst_hdr
            ).status_code
            == 403
        )

        # Invalid indicator_type rejected with 400
        assert (
            client.get(
                "/api/v1/intelligence/lookup?indicator=198.51.100.42&indicator_type=badtype", headers=op_hdr
            ).status_code
            == 400
        )

        # Operator can toggle rule and restore it
        t1 = client.post("/api/v1/intelligence/rules/AEGIS-RULE-T1078/toggle", json={"enabled": False}, headers=op_hdr)
        assert t1.status_code == 200
        t2 = client.post("/api/v1/intelligence/rules/AEGIS-RULE-T1078/toggle", json={"enabled": True}, headers=op_hdr)
        assert t2.status_code == 200


def test_sprint_06_1_cross_range_correlation_isolation():
    db = next(get_db())
    try:
        suffix = uuid.uuid4().hex[:8]
        scope_a = f"range-alpha-{suffix}"
        scope_b = f"range-beta-{suffix}"
        now = datetime.now(timezone.utc).isoformat()
        d_a = detection_engine.ingest_and_detect(
            db,
            {
                "source_id": "198.51.100.55",
                "source_service": "edge_gateway",
                "target_service": "auth_service",
                "event_type": "suspicious_login",
                "timestamp": now,
                "metrics": {"range_id": scope_a, "prior_failed_logins": 9},
            },
        )
        d_b = detection_engine.ingest_and_detect(
            db,
            {
                "source_id": "198.51.100.55",
                "source_service": "edge_gateway",
                "target_service": "auth_service",
                "event_type": "suspicious_login",
                "timestamp": now,
                "metrics": {"range_id": scope_b, "prior_failed_logins": 9},
            },
        )
        inc_a = correlation_engine.correlate(db, d_a)
        inc_b = correlation_engine.correlate(db, d_b)
        assert inc_a[0].incident_id != inc_b[0].incident_id
        assert inc_a[0].correlation_key.startswith(f"{scope_a}:")
        assert inc_b[0].correlation_key.startswith(f"{scope_b}:")

        chain_a = correlation_engine.correlate_attack_chain(db, "198.51.100.55", scope_id=scope_a)
        chain_b = correlation_engine.correlate_attack_chain(db, "198.51.100.55", scope_id=scope_b)
        assert chain_a["incident_count"] == 1
        assert chain_b["incident_count"] == 1
    finally:
        db.close()
