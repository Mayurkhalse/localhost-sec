"""
E2E Workflow E: Failure and Recovery Tests.
Tests worker failure, Redis disconnection, PostgreSQL connection failure,
duplicate stop requests, and invalid rollback inputs.
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.ddps.policy_stack import DynamicDefensivePolicyStack
from backend.app.main import app
from backend.app.orchestrator.persistence_service import RuntimePersistenceService
from backend.app.telemetry.redis_broker import RedisTelemetryBroker


@pytest.mark.e2e
def test_duplicate_stop_and_unknown_simulation_recovery():
    with TestClient(app) as client:
        s = client.post(
            "/api/simulations/start",
            json={"environment_id": "ENV-B", "scenario_id": "brute_force", "experiment_mode": "adaptive", "ground_truth_technique_id": "T1110"},
        )
        run_id = s.json()["run_id"]
        assert client.post(f"/api/simulations/{run_id}/stop").status_code == 200
        assert client.post(f"/api/simulations/{run_id}/stop").status_code == 200
        assert client.post("/api/simulations/00000000-0000-0000-0000-000000000000/stop").status_code == 404


@pytest.mark.e2e
def test_postgres_and_redis_failure_degrade_safely():
    # PostgreSQL unreachable
    bad_eng = create_engine("postgresql+psycopg2://postgres:postgrespassword@127.0.0.1:59999/localhost_db", connect_args={"connect_timeout": 1})
    BadSession = sessionmaker(autocommit=False, autoflush=False, bind=bad_eng)
    db = BadSession()
    try:
        outcome = RuntimePersistenceService().persist_episode_records_with_outcome(
            experiment_id="e2e-fail-pg",
            environment_id="env_b_adaptive",
            scenario_name="black_sky",
            step_records=[],
            final_metrics={},
            db=db,
        )
        assert outcome.success is False
        assert outcome.status == "degraded_failed"
    finally:
        db.close()

    # Redis unreachable degrades to local fan-out without crashing
    b = RedisTelemetryBroker(host="127.0.0.1", port=59998)
    b.publish_event("environment.telemetry", {"event_type": "environment.telemetry", "step": 1})
    assert b.published_events_count == 1

    # DDPS invalid input recovery
    ddps = DynamicDefensivePolicyStack()
    res = ddps.evaluate_and_rollback(float("nan"), step=1, emit_event=False)
    assert res.triggered is False and res.success is False
