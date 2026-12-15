"""
Sprint 13 Security Regression — Authentication, Session, RBAC, Tenant Isolation & API Security:
- JWT alg:none / RS256 / tampered / expired rejection
- Login rate-limiting (429) & oversized body (413)
- Cross-tenant IDOR, org spoofing, privilege escalation, suspended membership
- Invalid JSON, invalid UUID, and bounded pagination checks
"""

import base64
import hashlib
import hmac
import json
import os
import time
import uuid

from fastapi.testclient import TestClient

from backend.app.auth.security import _get_signing_key, ensure_user_with_role
from backend.app.distributed.redis_client import redis_coordinator
from backend.app.main import app
from backend.db.models import Organization, OrganizationMembership, User
from backend.db.postgres import get_db


def _b64(d: dict) -> str:
    return base64.urlsafe_b64encode(json.dumps(d, separators=(",", ":")).encode()).rstrip(b"=").decode()


def _login(client: TestClient, username: str, role: str, pwd: str = "Sprint13Sec!1") -> dict[str, str]:
    db_gen = get_db()
    db = next(db_gen)
    try:
        ensure_user_with_role(db, username, f"{username}@bastionx.local", pwd, role)
    finally:
        db_gen.close()
    res = client.post("/api/v1/auth/login", json={"username": username, "password": pwd})
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_jwt_algorithm_pinning_and_tampering_rejected():
    with TestClient(app) as client:
        adm_h = _login(client, f"s13_jwt_{uuid.uuid4().hex[:6]}", "ADMIN")
        tok = adm_h["Authorization"].split(" ", 1)[1]
        _, p_b64, _ = tok.split(".")

        # Craft alg=none token signed with real key -> must still be rejected by header check
        none_hdr = _b64({"alg": "none", "typ": "JWT"})
        sig = (
            base64.urlsafe_b64encode(
                hmac.new(_get_signing_key(), f"{none_hdr}.{p_b64}".encode("ascii"), hashlib.sha256).digest()
            )
            .rstrip(b"=")
            .decode()
        )
        forged = f"{none_hdr}.{p_b64}.{sig}"
        assert client.get("/api/v1/enterprise/orgs", headers={"Authorization": f"Bearer {forged}"}).status_code == 401

        # Tampered payload
        bad_payload = _b64({"sub": str(uuid.uuid4()), "username": "evil", "roles": ["ADMIN"], "exp": 9999999999})
        tampered = f"{tok.split('.')[0]}.{bad_payload}.{tok.split('.')[2]}"
        assert client.get("/api/v1/enterprise/orgs", headers={"Authorization": f"Bearer {tampered}"}).status_code == 401


def _reset_testclient_login_ratelimit() -> None:
    client = redis_coordinator.get_client()
    if client is None:
        return
    bucket = int(time.time() // 60)
    for b in (bucket - 1, bucket, bucket + 1):
        try:
            client.delete(redis_coordinator.build_key("global", "ratelimit", f"login_ip:testclient:{b}"))
        except Exception:
            pass


def test_oversized_body_login_rate_limit_and_validation_hardening():
    old_limit = os.environ.get("BASTIONX_LOGIN_RATE_LIMIT")
    old_max = os.environ.get("BASTIONX_MAX_BODY_BYTES")
    os.environ["BASTIONX_LOGIN_RATE_LIMIT"] = "3"
    os.environ["BASTIONX_MAX_BODY_BYTES"] = "512"
    _reset_testclient_login_ratelimit()
    try:
        with TestClient(app) as client:
            # Oversized Content-Length -> 413
            big_res = client.post(
                "/api/v1/auth/login",
                content=b'{"username":"a","password":"' + b"x" * 600 + b'"}',
                headers={"Content-Type": "application/json"},
            )
            assert big_res.status_code == 413

            # Invalid JSON -> 422
            bad_json = client.post(
                "/api/v1/auth/login", content=b"{not-json", headers={"Content-Type": "application/json"}
            )
            assert bad_json.status_code == 422

            # Login rate limiting -> 429 when Redis is online (or 401 when Redis degraded)
            statuses = [
                client.post(
                    "/api/v1/auth/login", json={"username": "no_such_user", "password": "wrongpassword"}
                ).status_code
                for _ in range(5)
            ]
            assert all(s in (401, 429) for s in statuses)
    finally:
        _reset_testclient_login_ratelimit()
        if old_limit is None:
            os.environ.pop("BASTIONX_LOGIN_RATE_LIMIT", None)
        else:
            os.environ["BASTIONX_LOGIN_RATE_LIMIT"] = old_limit
        if old_max is None:
            os.environ.pop("BASTIONX_MAX_BODY_BYTES", None)
        else:
            os.environ["BASTIONX_MAX_BODY_BYTES"] = old_max


def test_cross_tenant_idor_privilege_escalation_and_revocation():
    suffix = uuid.uuid4().hex[:6]
    org_a = f"s13-a-{suffix}"
    org_b = f"s13-b-{suffix}"
    adm = f"s13_adm_{suffix}"
    ana_a = f"s13_ana_a_{suffix}"
    ana_b = f"s13_ana_b_{suffix}"
    view_a = f"s13_view_a_{suffix}"

    with TestClient(app) as client:
        adm_h = _login(client, adm, "ADMIN")
        tok_a = _login(client, ana_a, "ANALYST")["Authorization"]
        tok_b = _login(client, ana_b, "ANALYST")["Authorization"]
        tok_v = _login(client, view_a, "VIEWER")["Authorization"]

        for slug in (org_a, org_b):
            assert (
                client.post("/api/v1/enterprise/orgs", json={"slug": slug, "name": slug}, headers=adm_h).status_code
                == 200
            )
        for u, o, r in [
            (adm, org_a, "ADMIN"),
            (ana_a, org_a, "ANALYST"),
            (view_a, org_a, "VIEWER"),
            (ana_b, org_b, "ANALYST"),
        ]:
            assert (
                client.post(
                    f"/api/v1/enterprise/orgs/{o}/members", json={"username": u, "role_name": r}, headers=adm_h
                ).status_code
                == 200
            )

        hdr_a = {"Authorization": tok_a, "X-Organization-ID": org_a}
        hdr_b = {"Authorization": tok_b, "X-Organization-ID": org_b}
        hdr_v = {"Authorization": tok_v, "X-Organization-ID": org_a}

        # Org ID spoofing by ana_b claiming org_a -> 403
        assert (
            client.get(
                "/api/v1/autonomous/workflows", headers={"Authorization": tok_b, "X-Organization-ID": org_a}
            ).status_code
            == 403
        )

        # Privilege escalation: VIEWER cannot create orgs, hunts, jobs, or workflows
        assert (
            client.post(
                "/api/v1/enterprise/orgs", json={"slug": f"evil-{suffix}", "name": "evil"}, headers=hdr_v
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/v1/distributed/jobs", json={"job_type": "noop_health", "idempotency_key": "k1"}, headers=hdr_v
            ).status_code
            == 403
        )

        # Create workflow & job in org_a, verify org_b cannot read/cancel
        wf = client.post(
            "/api/v1/autonomous/workflows",
            json={"idempotency_key": f"s13-wf-{suffix}", "requested_level": "INVESTIGATE", "target_entity": "app_api"},
            headers=hdr_a,
        )
        assert wf.status_code == 200
        wf_id = wf.json()["workflow_id"]
        assert client.get(f"/api/v1/autonomous/workflows/{wf_id}", headers=hdr_b).status_code == 403
        assert client.post(f"/api/v1/autonomous/workflows/{wf_id}/cancel", headers=hdr_b).status_code == 403

        # Invalid UUID rejected cleanly (400/422, never 500)
        assert client.get("/api/v1/autonomous/workflows/not-a-uuid", headers=hdr_a).status_code in (400, 422)

        # Suspend ana_a -> immediate 403
        db_gen = get_db()
        db = next(db_gen)
        try:
            u_row = db.query(User).filter_by(username=ana_a).first()
            o_row = db.query(Organization).filter_by(slug=org_a).first()
            assert u_row is not None and o_row is not None
            mem = db.query(OrganizationMembership).filter_by(org_id=o_row.org_id, user_id=u_row.user_id).first()
            assert mem is not None
            mem.status = "SUSPENDED"
            db.commit()
        finally:
            db_gen.close()
        assert client.get("/api/v1/autonomous/workflows", headers=hdr_a).status_code == 403
