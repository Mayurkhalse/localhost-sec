"""
E2E Persistence Workflow.
Runs an end-to-end simulation step loop and verifies real PostgreSQL 16 persistence,
reload verification, and clean teardown of all 5 record types.
"""

import os
import uuid
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from backend.app.environments.network_defense_env import NetworkDefenseEnv
from backend.app.orchestrator.persistence_service import RuntimePersistenceService
from backend.db.migrations import run_migrations
from backend.db.models import ActionApproval, EvaluationResult, RLAction, SecurityViolation, SimulationRun
from backend.db.postgres import Base, DEFAULT_DATABASE_URL
from backend.db.seed import seed_database


@pytest.mark.e2e
def test_e2e_persistence_workflow_on_postgres():
    url = os.getenv("TEST_POSTGRES_URL") or os.getenv("DATABASE_URL") or DEFAULT_DATABASE_URL
    if "sqlite" in url:
        pytest.skip("PostgreSQL E2E persistence requires PostgreSQL URL")

    eng = create_engine(url, pool_pre_ping=True, connect_args={"connect_timeout": 2})
    try:
        with eng.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:
        pytest.fail(f"PostgreSQL 16 unreachable for E2E persistence test: {exc}")

    Base.metadata.create_all(bind=eng)
    run_migrations(eng)
    PgSession = sessionmaker(autocommit=False, autoflush=False, bind=eng)
    s = PgSession()
    try:
        seed_database(s)
    finally:
        s.close()

    env = NetworkDefenseEnv(environment_id="env_b_adaptive", scenario_name="held_out_evaluation", max_steps=15, seed=7)
    obs, _ = env.reset(seed=7)
    records = []
    latest = {}
    for step in range(1, 6):
        obs, rew, _, _, info = env.step([1, 1, 1, 1, 1, 1, 1, 1])
        latest = info
        records.append({
            "step": step,
            "state_vector": [float(x) for x in obs],
            "proposed_action": [1, 1, 1, 1, 1, 1, 1, 1],
            "enforced_policy": info["enforced_policy"],
            "reward": rew,
            "is_approved": True,
            "violations": [],
        })

    svc = RuntimePersistenceService()
    s_write = PgSession()
    run_id = None
    try:
        outcome = svc.persist_episode_records_with_outcome(
            experiment_id=f"e2e-pg-{uuid.uuid4().hex[:6]}",
            environment_id="env_b_adaptive",
            scenario_name="held_out_evaluation",
            step_records=records,
            final_metrics=latest["metrics"],
            db=s_write,
        )
        assert outcome.success is True
        run_id = outcome.run_id
    finally:
        s_write.close()

    try:
        s_read = PgSession()
        try:
            rid = uuid.UUID(run_id)
            assert s_read.query(SimulationRun).filter_by(run_id=rid).count() == 1
            assert s_read.query(RLAction).filter_by(run_id=rid).count() == 5
            assert s_read.query(ActionApproval).filter_by(run_id=rid).count() == 5
            assert s_read.query(EvaluationResult).filter_by(run_id=rid).count() == 1
        finally:
            s_read.close()
    finally:
        if run_id:
            rid = uuid.UUID(run_id)
            s_del = PgSession()
            try:
                s_del.query(SecurityViolation).filter_by(run_id=rid).delete()
                s_del.query(ActionApproval).filter_by(run_id=rid).delete()
                s_del.query(RLAction).filter_by(run_id=rid).delete()
                s_del.query(EvaluationResult).filter_by(run_id=rid).delete()
                s_del.query(SimulationRun).filter_by(run_id=rid).delete()
                s_del.commit()
            finally:
                s_del.close()
