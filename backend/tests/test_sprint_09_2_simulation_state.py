"""
Sprint 09.2 Backend Tests:
Verifies explicit NOT_STARTED / QUEUED / RUNNING / COMPLETED / FAILED experiment report states,
404 for unknown experiments, and AI reasoning auth/tenant boundaries.
"""

import uuid

import pytest
from fastapi.testclient import TestClient

from backend.app.auth.security import ensure_user_with_role
from backend.app.main import app
from backend.app.orchestrator.training_service import trainer_service
from backend.db.models import SecurityIncident
from backend.db.postgres import SessionLocal


def test_exp_live_not_started_and_unknown_404():
    prev_exp = trainer_service.experiments.pop("exp-live", None)
    try:
        with TestClient(app) as client:
            res = client.get("/api/v1/experiments/exp-live/report")
            assert res.status_code == 200
            data = res.json()
            assert data["status"] == "NOT_STARTED"
            assert data["benchmark_summary"] is None
            assert data["aggregated_metrics"] is None

            unk = client.get("/api/v1/experiments/does-not-exist-999/report")
            assert unk.status_code == 404
    finally:
        if prev_exp is not None:
            trainer_service.experiments["exp-live"] = prev_exp


def test_experiment_report_reflects_queued_running_failed_completed_and_no_leakage():
    exp_id = f"exp-s92-{uuid.uuid4().hex[:6]}"
    try:
        for state_name in ("QUEUED", "RUNNING", "FAILED", "COMPLETED"):
            trainer_service.experiments[exp_id] = {
                "experiment_id": exp_id,
                "run_id": f"run-{state_name.lower()}",
                "status": state_name,
                "error": "Simulated worker crash" if state_name == "FAILED" else None,
                "episodes": [],
                "started_at": "2026-12-14T12:00:00Z",
                "ended_at": None,
            }
            with TestClient(app) as client:
                r = client.get(f"/api/v1/experiments/{exp_id}/report")
                assert r.status_code == 200
                body = r.json()
                assert body["status"] == state_name
                assert body["run_id"] == f"run-{state_name.lower()}"
                if state_name == "FAILED":
                    assert body["error"] == "Simulated worker crash"
    finally:
        trainer_service.experiments.pop(exp_id, None)


@pytest.mark.integration
def test_ai_reasoning_requires_auth_and_blocks_cross_tenant_incident():
    s = uuid.uuid4().hex[:6]
    org_a, org_b = f"s92-a-{s}", f"s92-b-{s}"
    db = SessionLocal()
    try:
        ensure_user_with_role(db, f"s92_adm_{s}", f"s92_adm_{s}@bastionx.local", "Sprint092Pass!1", "ADMIN")
        ensure_user_with_role(db, f"s92_ub_{s}", f"s92_ub_{s}@bastionx.local", "Sprint092Pass!1", "ANALYST")
        inc = SecurityIncident(
            correlation_key=f"{org_a}:198.51.100.42:{s}",
            source_id="198.51.100.42",
            target_service="app_api",
            technique_id="T1190",
            severity="HIGH",
            status="OPEN",
            detection_count=1,
            summary="Org A incident",
        )
        db.add(inc)
        db.commit()
        db.refresh(inc)
        inc_id = str(inc.incident_id)
    finally:
        db.close()

    with TestClient(app) as client:
        assert client.post("/api/v1/ai/reason", json={"incident_id": inc_id}).status_code == 401
        adm_tok = client.post(
            "/api/v1/auth/login", json={"username": f"s92_adm_{s}", "password": "Sprint092Pass!1"}
        ).json()["access_token"]
        adm_h = {"Authorization": f"Bearer {adm_tok}"}
        for slug in (org_a, org_b):
            client.post("/api/v1/enterprise/orgs", json={"slug": slug, "name": slug}, headers=adm_h)
        client.post(
            f"/api/v1/enterprise/orgs/{org_b}/members",
            json={"username": f"s92_ub_{s}", "role_name": "ANALYST"},
            headers=adm_h,
        )
        ub_tok = client.post(
            "/api/v1/auth/login", json={"username": f"s92_ub_{s}", "password": "Sprint092Pass!1"}
        ).json()["access_token"]
        res = client.post(
            "/api/v1/ai/reason",
            json={"incident_id": inc_id},
            headers={"Authorization": f"Bearer {ub_tok}", "X-Organization-ID": org_b},
        )
        assert res.status_code == 403
