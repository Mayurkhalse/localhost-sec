import os

from fastapi.testclient import TestClient

from backend.app.main import app
from backend.db.postgres import SessionLocal, init_db
from backend.db.seed import seed_database


def test_seed_database_creates_idempotent_multi_org_rbac_users():
    init_db()
    db = SessionLocal()
    try:
        r1 = seed_database(db)
        r2 = seed_database(db)
        assert r1["status"] == "seeded"
        assert r2["demo_organizations"] == 3
        assert r2["demo_users"] == 5
    finally:
        db.close()

    pwd = os.getenv("BASTIONX_DEMO_PASSWORD", "BastionXDemo!2026")
    with TestClient(app) as client:
        # 1. demo_admin can switch across all 3 demo orgs
        adm_tok = client.post("/api/v1/auth/login", json={"username": "demo_admin", "password": pwd}).json()[
            "access_token"
        ]
        for slug in ("acme-soc", "finbank-sec", "cloudops-range"):
            sw = client.post(
                "/api/v1/enterprise/orgs/switch",
                json={"org_id": slug},
                headers={"Authorization": f"Bearer {adm_tok}"},
            )
            assert sw.status_code == 200
            assert sw.json()["slug"] == slug

        # 2. demo_analyst has ANALYST in acme-soc, VIEWER in finbank-sec, and NO access to cloudops-range
        ana_tok = client.post("/api/v1/auth/login", json={"username": "demo_analyst", "password": pwd}).json()[
            "access_token"
        ]
        sw_acme = client.post(
            "/api/v1/enterprise/orgs/switch",
            json={"org_id": "acme-soc"},
            headers={"Authorization": f"Bearer {ana_tok}"},
        )
        assert sw_acme.status_code == 200
        assert sw_acme.json()["role_name"] == "ANALYST"

        sw_fin = client.post(
            "/api/v1/enterprise/orgs/switch",
            json={"org_id": "finbank-sec"},
            headers={"Authorization": f"Bearer {ana_tok}"},
        )
        assert sw_fin.status_code == 200
        assert sw_fin.json()["role_name"] == "VIEWER"

        sw_cloud = client.post(
            "/api/v1/enterprise/orgs/switch",
            json={"org_id": "cloudops-range"},
            headers={"Authorization": f"Bearer {ana_tok}"},
        )
        assert sw_cloud.status_code == 403

        # 3. demo_viewer cannot propose defense / inject custom telemetry
        view_tok = client.post("/api/v1/auth/login", json={"username": "demo_viewer", "password": pwd}).json()[
            "access_token"
        ]
        tel = client.post(
            "/api/v1/aegis/telemetry",
            json={
                "source_id": "198.51.100.1",
                "source_service": "edge_gateway",
                "target_service": "app_api",
                "event_type": "exploit_attempt",
                "metrics": {"app_exploit_score": 0.9},
            },
            headers={"Authorization": f"Bearer {view_tok}"},
        )
        assert tel.status_code == 403
