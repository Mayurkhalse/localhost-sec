"""
Unit & Integration Tests for SimulationLifecycleManager (Task E4 & E5).
"""

import uuid
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.main import app
from backend.app.orchestrator.simulation_lifecycle import SimulationLifecycleManager, SimulationState
from backend.db.models import EvaluationResult
from backend.db.postgres import Base, get_db
from backend.db.seed import seed_database


def test_simulation_state_transition_validation():
    SimulationLifecycleManager.validate_transition(SimulationState.CREATED, SimulationState.INITIALIZING)
    SimulationLifecycleManager.validate_transition(SimulationState.RUNNING, SimulationState.STOPPING)
    with pytest.raises(HTTPException) as exc:
        SimulationLifecycleManager.validate_transition(SimulationState.COMPLETED, SimulationState.RUNNING)
    assert exc.value.status_code == 409


def test_idempotent_and_concurrent_stop_computes_metrics_once():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    seed_sess = SessionLocal()
    seed_database(seed_sess)
    seed_sess.close()

    def override_db():
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_db
    try:
        client = TestClient(app)
        start_resp = client.post("/api/simulations/start", json={
            "environment_id": "ENV-B",
            "experiment_mode": "adaptive",
            "scenario_id": "brute_force",
            "ground_truth_technique_id": "T1110",
        })
        assert start_resp.status_code == 200
        run_id = start_resp.json()["run_id"]
        assert start_resp.json()["lifecycle_state"] == "RUNNING"

        # Repeated stop calls are idempotent
        stop1 = client.post(f"/api/simulations/{run_id}/stop")
        assert stop1.status_code == 200
        assert stop1.json()["lifecycle_state"] == "COMPLETED"

        stop2 = client.post(f"/api/simulations/{run_id}/stop")
        assert stop2.status_code == 200
        assert stop2.json()["status"] == "already_completed"

        # Verify EvaluationResult was created exactly once
        check_db = SessionLocal()
        eval_rows = check_db.query(EvaluationResult).filter_by(run_id=uuid.UUID(run_id)).all()
        check_db.close()
        assert len(eval_rows) == 1
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(bind=engine)


def test_simulation_cancel_and_unknown_id_404():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    seed_sess = SessionLocal()
    seed_database(seed_sess)
    seed_sess.close()

    def override_db():
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_db
    try:
        client = TestClient(app)
        assert client.post(f"/api/simulations/{uuid.uuid4()}/stop").status_code == 404

        start_resp = client.post("/api/simulations/start", json={
            "environment_id": "ENV-A",
            "experiment_mode": "static",
            "scenario_id": "brute_force",
            "ground_truth_technique_id": "T1110",
        })
        run_id = start_resp.json()["run_id"]
        cancel_resp = client.post(f"/api/simulations/{run_id}/cancel")
        assert cancel_resp.status_code == 200
        assert cancel_resp.json()["lifecycle_state"] == "CANCELLED"
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(bind=engine)


@pytest.mark.asyncio
async def test_hydration_failure_marks_failed_and_tears_down():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    seed_database(db)
    mgr = SimulationLifecycleManager()

    try:
        with patch("backend.app.orchestrator.simulation_lifecycle.ephemeral_neo4j.hydrate_environment", side_effect=RuntimeError("Neo4j down")):
            with patch("backend.app.orchestrator.simulation_lifecycle.ephemeral_neo4j.snapshot_and_teardown", new_callable=AsyncMock) as mock_td:
                with pytest.raises(HTTPException) as exc:
                    await mgr.start_simulation(
                        db=db,
                        environment_id="ENV-B",
                        experiment_mode="adaptive",
                        scenario_id="brute_force",
                        ground_truth_technique_id="T1110",
                        catalog_version_id="attack-stix-v16.1",
                        configuration={},
                    )
                assert exc.value.status_code == 500
                assert mock_td.called
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)
