"""
PostgreSQL 16 Integration Tests for RuntimePersistenceService.
Tests real PostgreSQL schema migrations, nullable vs available evaluation metrics,
foreign-key integrity, transaction rollback, reload verification, and connection failures.
"""

import os
import uuid
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from backend.app.orchestrator.persistence_service import RuntimePersistenceService
from backend.db.migrations import run_migrations
from backend.db.models import (
    ActionApproval,
    EvaluationResult,
    RLAction,
    SecurityViolation,
    SimulationRun,
)
from backend.db.postgres import Base, DEFAULT_DATABASE_URL
from backend.db.seed import seed_database


def _get_pg_engine():
    url = os.getenv("TEST_POSTGRES_URL") or os.getenv("DATABASE_URL") or DEFAULT_DATABASE_URL
    if "sqlite" in url:
        pytest.skip("PostgreSQL integration test requires a PostgreSQL URL")
    eng = create_engine(url, pool_pre_ping=True, connect_args={"connect_args_timeout": 2} if False else {"connect_timeout": 2})
    try:
        with eng.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:
        pytest.fail(f"PostgreSQL 16 is not reachable at {url}: {exc}")
    Base.metadata.create_all(bind=eng)
    run_migrations(eng)
    return eng


def _cleanup_run(session_factory, run_id_str: str) -> None:
    run_uuid = uuid.UUID(run_id_str)
    s = session_factory()
    try:
        s.query(SecurityViolation).filter_by(run_id=run_uuid).delete()
        s.query(ActionApproval).filter_by(run_id=run_uuid).delete()
        s.query(RLAction).filter_by(run_id=run_uuid).delete()
        s.query(EvaluationResult).filter_by(run_id=run_uuid).delete()
        s.query(SimulationRun).filter_by(run_id=run_uuid).delete()
        s.commit()
    finally:
        s.close()


@pytest.mark.integration
def test_postgres_persists_and_reloads_all_five_record_types():
    eng = _get_pg_engine()
    PgSession = sessionmaker(autocommit=False, autoflush=False, bind=eng)
    s = PgSession()
    try:
        seed_database(s)
    finally:
        s.close()

    svc = RuntimePersistenceService()
    created_runs = []
    try:
        # 1. Episode with nullable/unavailable telemetry metrics + violation
        s1 = PgSession()
        try:
            outcome = svc.persist_episode_records_with_outcome(
                experiment_id=f"pg-int-{uuid.uuid4().hex[:8]}",
                environment_id="env_b_adaptive",
                scenario_name="black_sky",
                step_records=[
                    {
                        "step": 1,
                        "state_vector": [0.1] * 14,
                        "proposed_action": [1, 1, 1, 1, 1, 1, 1, 1],
                        "enforced_policy": {"edge_rate_limit_level": 1},
                        "reward": 0.8,
                        "is_approved": True,
                        "violations": [],
                    },
                    {
                        "step": 2,
                        "state_vector": [0.2] * 14,
                        "proposed_action": [0, 0, 0, 0, 0, 0, 0, 0],
                        "enforced_policy": {"edge_rate_limit_level": 1},
                        "reward": -0.3,
                        "is_approved": False,
                        "rejection_reason": "Omega Violation (OMEGA_3)",
                        "violations": [
                            {
                                "invariant_code": "OMEGA_3",
                                "attempted_action": {"segmentation_mode": 0},
                                "severity": "high",
                            }
                        ],
                    },
                ],
                final_metrics={
                    "effective_availability_pct": 88.5,
                    "mean_time_to_containment_s": 4.2,
                    "blast_radius_factor": 0.1,
                    "resilience_degradation_index": 0.12,
                },
                db=s1,
            )
        finally:
            s1.close()

        assert outcome.success is True
        assert outcome.status == "persisted"
        assert outcome.run_id is not None
        assert outcome.persisted_counts == {
            "simulation_runs": 1,
            "rl_actions": 2,
            "action_approvals": 2,
            "security_violations": 1,
            "evaluation_results": 1,
        }
        created_runs.append(outcome.run_id)

        # Reload in a fresh session and verify FK links + NULL unavailable fields
        s_verify = PgSession()
        try:
            run_uuid = uuid.UUID(outcome.run_id)
            sr = s_verify.query(SimulationRun).filter_by(run_id=run_uuid).one()
            rls = s_verify.query(RLAction).filter_by(run_id=run_uuid).all()
            apps = s_verify.query(ActionApproval).filter_by(run_id=run_uuid).all()
            viols = s_verify.query(SecurityViolation).filter_by(run_id=run_uuid).all()
            ev = s_verify.query(EvaluationResult).filter_by(run_id=run_uuid).one()

            assert sr.environment_id == "ENV-B"
            assert len(rls) == 2
            assert len(apps) == 2
            assert len(viols) == 1
            assert {a.rl_action_id for a in apps} == {r.rl_action_id for r in rls}
            assert viols[0].approval_id in {a.approval_id for a in apps}
            assert float(ev.legitimate_success_rate) == pytest.approx(0.885, abs=1e-4)
            assert ev.false_positive_rate is None
            assert ev.latency_p50_ms is None
            assert ev.latency_p95_ms is None
        finally:
            s_verify.close()

        # 2. Repeated persistence for same experiment creates a distinct SimulationRun cleanly
        s2 = PgSession()
        try:
            outcome2 = svc.persist_episode_records_with_outcome(
                experiment_id="pg-int-repeat",
                environment_id="env_a_baseline",
                scenario_name="held_out_evaluation",
                step_records=[],
                final_metrics={},
                db=s2,
            )
        finally:
            s2.close()
        assert outcome2.success is True
        assert outcome2.run_id is not None
        assert outcome2.run_id != outcome.run_id
        created_runs.append(outcome2.run_id)
    finally:
        for rid in created_runs:
            _cleanup_run(PgSession, rid)


@pytest.mark.integration
def test_postgres_transaction_rollback_and_connection_failure():
    eng = _get_pg_engine()
    PgSession = sessionmaker(autocommit=False, autoflush=False, bind=eng)
    svc = RuntimePersistenceService()

    # Invalid step_number triggers rollback and reports failing table/operation
    s = PgSession()
    try:
        before_runs = s.query(SimulationRun).count()
        outcome = svc.persist_episode_records_with_outcome(
            experiment_id="pg-int-rollback",
            environment_id="env_b_adaptive",
            scenario_name="black_sky",
            step_records=[{"step": "not-an-integer"}],
            final_metrics={},
            db=s,
        )
        after_runs = s.query(SimulationRun).count()
    finally:
        s.close()

    assert outcome.success is False
    assert outcome.status == "degraded_failed"
    assert outcome.failed_table == "rl_actions"
    assert outcome.failed_operation == "insert"
    assert after_runs == before_runs

    # Connection failure handling against unreachable port
    bad_eng = create_engine("postgresql+psycopg2://postgres:postgrespassword@127.0.0.1:59999/localhost_db", connect_args={"connect_timeout": 1})
    BadSession = sessionmaker(autocommit=False, autoflush=False, bind=bad_eng)
    bad_s = BadSession()
    try:
        conn_outcome = svc.persist_episode_records_with_outcome(
            experiment_id="pg-int-conn-fail",
            environment_id="env_b_adaptive",
            scenario_name="black_sky",
            step_records=[],
            final_metrics={},
            db=bad_s,
        )
    finally:
        bad_s.close()

    assert conn_outcome.success is False
    assert conn_outcome.status == "degraded_failed"
    assert conn_outcome.run_id is None
    assert conn_outcome.error is not None
