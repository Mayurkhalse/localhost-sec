"""
Adversarial Authentication, JWT Security & RBAC E2E Tests.
"""

import os
import time
import uuid
import pytest
from fastapi.testclient import TestClient

from backend.app.auth.security import create_access_token, validate_auth_configuration
from backend.app.main import app


@pytest.mark.e2e
def test_jwt_tampering_expiration_and_production_secret_guard(monkeypatch):
    # Production startup fails safely when BASTIONX_AUTH_SECRET is absent
    monkeypatch.setenv("BASTIONX_ENV", "production")
    monkeypatch.delenv("BASTIONX_AUTH_SECRET", raising=False)
    with pytest.raises(RuntimeError, match="BASTIONX_AUTH_SECRET"):
        validate_auth_configuration()

    monkeypatch.setenv("BASTIONX_ENV", "development")
    monkeypatch.setenv("BASTIONX_AUTH_SECRET", "dev-persistent-signing-secret-at-least-32-chars")
    validate_auth_configuration()

    with TestClient(app) as client:
        # Unauthenticated rejected
        assert client.get("/api/v1/auth/me").status_code == 401
        # Malformed JWT rejected
        assert client.get("/api/v1/auth/me", headers={"Authorization": "Bearer not.a.jwt"}).status_code == 401

        # Tampered signature rejected
        valid_tok = create_access_token(str(uuid.uuid4()), "alice", ["ADMIN"], ttl_seconds=60)
        h, p, s = valid_tok.split(".")
        tampered = f"{h}.{p}.{'A' * len(s)}"
        assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tampered}"}).status_code == 401

        # Expired token rejected
        expired_tok = create_access_token(str(uuid.uuid4()), "alice", ["ADMIN"], ttl_seconds=-5)
        assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired_tok}"}).status_code == 401


@pytest.mark.e2e
def test_rbac_roles_and_privilege_escalation_blocked():
    os.environ["BASTIONX_BOOTSTRAP_SECRET"] = "e2e-bootstrap-secret"
    suffix = uuid.uuid4().hex[:8]
    with TestClient(app) as client:
        # Escalation without bootstrap secret blocked
        esc = client.post(
            "/api/v1/auth/register",
            json={"username": f"esc_{suffix}", "email": f"esc_{suffix}@bastionx.local", "password": "StrongPassword!123", "role": "ADMIN"},
        )
        assert esc.status_code == 403

        # Register VIEWER, ANALYST, SECURITY_OPERATOR, ADMIN
        tokens = {}
        for role in ("VIEWER", "ANALYST", "SECURITY_OPERATOR", "ADMIN"):
            uname = f"rbac_{role.lower()}_{suffix}"
            hdrs = {"X-Bootstrap-Secret": "e2e-bootstrap-secret"} if role != "VIEWER" else {}
            r = client.post(
                "/api/v1/auth/register",
                json={"username": uname, "email": f"{uname}@bastionx.local", "password": "StrongPassword!123", "role": role},
                headers=hdrs,
            )
            assert r.status_code == 201
            tokens[role] = r.json()["access_token"]

        # VIEWER cannot propose defense
        assert client.post(
            "/api/v1/aegis/defense/propose",
            json={"action": [1] * 8},
            headers={"Authorization": f"Bearer {tokens['VIEWER']}"},
        ).status_code == 403

        # ANALYST can view incidents but cannot assign roles
        assert client.get(
            "/api/v1/aegis/incidents",
            headers={"Authorization": f"Bearer {tokens['ANALYST']}"},
        ).status_code == 200
        assert client.post(
            f"/api/v1/auth/users/rbac_viewer_{suffix}/role?role=ADMIN",
            headers={"Authorization": f"Bearer {tokens['ANALYST']}"},
        ).status_code == 403

        # ADMIN can assign roles
        assert client.post(
            f"/api/v1/auth/users/rbac_viewer_{suffix}/role?role=ANALYST",
            headers={"Authorization": f"Bearer {tokens['ADMIN']}"},
        ).status_code == 200
        time.sleep(0.01)
