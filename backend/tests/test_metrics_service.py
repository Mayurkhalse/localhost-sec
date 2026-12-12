"""
Unit & Integration Tests for MetricsAggregationService and Report/Metrics Endpoints (Task E3).
"""

import uuid

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.main import app
from backend.app.orchestrator.metrics_service import metrics_aggregator
from backend.db.models import (
    ActionApproval,
    SecurityObservation,
    SimulationRun,
    TechniqueDetection,
    TelemetryMetric,
)
from backend.db.postgres import Base
from backend.db.seed import seed_database


def test_aggregate_episodes_empty_returns_nulls_not_fabricated():
    res = metrics_aggregator.aggregate_episodes([])
    assert res["total_episodes"] == 0
    assert res["completed_episodes"] == 0
    assert res["average_episode_reward"] is None
    assert res["detection_rate"] is None
    assert res["mitigation_rate"] is None
    assert res["benchmark_summary"] == {}


def test_aggregate_episodes_computes_real_values():
    episodes = [
        {
            "episode": 1,
            "status": "completed",
            "duration_seconds": 2.0,
            "rewards": {"env_b_adaptive": 10.0},
            "attack_attempts": 10,
            "detected_attacks": 8,
            "blocked_attacks": 6,
            "successful_attacks": 4,
            "worker_metrics": {
                "env_b_adaptive": {
                    "effective_availability_pct": 92.5,
                    "blast_radius_factor": 0.0,
                    "mean_time_to_containment_s": 2.0,
                    "resilience_degradation_index": 3.2,
                    "policy_churn_count": 5,
                    "security_invariant_violations": 1,
                    "total_legitimate_requests": 100,
                    "successful_legitimate_requests": 92,
                }
            },
        },
        {
            "episode": 2,
            "status": "failed",
            "duration_seconds": 1.0,
            "rewards": {"env_b_adaptive": 0.0},
        },
    ]
    res = metrics_aggregator.aggregate_episodes(episodes)
    assert res["total_episodes"] == 2
    assert res["completed_episodes"] == 1
    assert res["failed_episodes"] == 1
    assert res["average_episode_reward"] == 10.0
    assert res["cumulative_reward"] == 10.0
    assert res["detection_rate"] == 0.8
    assert res["mitigation_rate"] == 0.6
    assert res["policy_actions_executed"] == 5
    assert res["policy_actions_rejected"] == 1
    assert res["benchmark_summary"]["env_b_adaptive"]["availability"] == "92.5%"


def test_unknown_experiment_report_returns_404():
    client = TestClient(app)
    resp = client.get("/api/v1/experiments/nonexistent-exp-999/report")
    assert resp.status_code == 404


def test_aggregate_simulation_from_db_with_real_records():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_database(db)
        run_id = uuid.uuid4()
        corr_id = uuid.uuid4()
        sim = SimulationRun(
            run_id=run_id,
            environment_id="ENV-B",
            experiment_mode="adaptive",
            scenario_id="brute_force",
            ground_truth_technique_id="T1110",
            catalog_version_id="attack-stix-v16.1",
            status="completed",
        )
        db.add(sim)
        db.add(TelemetryMetric(
            run_id=run_id, environment_id="ENV-B", node_id="auth_service",
            cpu_pct=40.0, memory_pct=50.0, req_per_sec=120.0, auth_latency_ms=25.0, error_rate_pct=5.0,
        ))
        db.add(SecurityObservation(
            run_id=run_id, correlation_id=corr_id, source="auth", event_type="failed_login", severity="high",
        ))
        db.add(TechniqueDetection(
            run_id=run_id, correlation_id=corr_id, inferred_technique_id="T1110", detector_id="det-1", confidence=0.9,
        ))
        db.add(ActionApproval(
            run_id=run_id, correlation_id=corr_id, schema_valid=True, parameter_bounds_valid=True,
            security_invariant_valid=True, stability_check_valid=True, ddps_decision="approved",
        ))
        db.commit()

        agg = metrics_aggregator.aggregate_simulation_from_db(db, run_id, blast_radius_fraction=0.0)
        assert agg["attack_attempts"] == 1
        assert agg["detected_attacks"] == 1
        assert agg["blocked_attacks"] == 1
        assert agg["detection_rate"] == 1.0
        assert agg["mitigation_rate"] == 1.0
        assert agg["average_response_time_ms"] == 25.0
        assert agg["legitimate_success_rate"] == 0.95
        assert agg["ground_truth_matched"] is True
        assert agg["resource_utilization"] == {"avg_cpu_pct": 40.0, "avg_memory_pct": 50.0}
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)
