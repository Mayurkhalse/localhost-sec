"""
Sprint 07 Unit & Adversarial Tests:
Threat Hunting bounds, Behavioral Anomaly baselines (cold-start, missing telemetry,
dedup, isolation), Attack Graph degraded mode, and Migration 005.
"""

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.aegis.behavioral_detection import BehavioralAnomalyEngine
from backend.app.threat_hunting.attack_graph import AttackGraphQuery, AttackGraphService
from backend.app.threat_hunting.engine import ThreatHuntingEngine
from backend.db.migrations import run_migrations
from backend.db.postgres import Base


def _sqlite_session():
    eng = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=eng)
    run_migrations(eng)
    return sessionmaker(autocommit=False, autoflush=False, bind=eng)()


def test_hunt_query_validation_bounds():
    eng = ThreatHuntingEngine()
    with pytest.raises(ValueError):
        eng.query_service.validate_query("drop_table", {})
    with pytest.raises(ValueError):
        eng.query_service.validate_query("ioc", {"blob": "x" * 5000})
    with pytest.raises(ValueError):
        eng.query_service.validate_query("ioc", {}, lookback_hours=1000)
    ht, _spec, hrs, lim = eng.query_service.validate_query("IOC", {"indicator": "198.51.100.42"}, 48, 999)
    assert ht == "ioc"
    assert hrs == 48
    assert lim == 200


def test_behavioral_anomaly_cold_start_missing_dedup_and_isolation():
    db = _sqlite_session()
    try:
        behav = BehavioralAnomalyEngine(min_samples=5, z_threshold=3.0)

        # Missing / invalid telemetry never classified as normal
        for bad in (None, True, "nan", float("nan"), float("inf")):
            res = behav.evaluate_metric(db, "range-1", "app_api", "rps", bad)
            assert res.status == "MISSING_TELEMETRY"

        # Cold-start samples (5)
        for i in range(5):
            r = behav.evaluate_metric(db, "range-1", "app_api", "rps", 100.0 + i, event_id=f"ev-{i}")
            assert r.cold_start is True
            assert r.status == "COLD_START"

        # Duplicate event suppressed without inflating baseline or score
        dup = behav.evaluate_metric(db, "range-1", "app_api", "rps", 9999.0, event_id="ev-4")
        assert dup.status == "DUPLICATE"

        # Normal observation
        ok = behav.evaluate_metric(db, "range-1", "app_api", "rps", 102.0, event_id="ev-norm")
        assert ok.status == "OK"

        # Anomalous spike
        anom = behav.evaluate_metric(db, "range-1", "app_api", "rps", 850.0, event_id="ev-spike")
        assert anom.status == "ANOMALY"
        assert anom.anomaly_id is not None
        assert 0.5 <= anom.confidence <= 1.0

        # Tenant/range isolation: range-2 is still in cold start
        r2 = behav.evaluate_metric(db, "range-2", "app_api", "rps", 850.0, event_id="ev-r2")
        assert r2.cold_start is True
    finally:
        db.close()


def test_attack_graph_explicit_degraded_state_without_neo4j():
    db = _sqlite_session()
    try:

        class _OfflineNeo4j:
            def _get_driver(self):
                return None

        svc = AttackGraphService(graph_manager=_OfflineNeo4j())  # type: ignore[arg-type]
        res = svc.build_graph(db, AttackGraphQuery(scope_id="range-offline", max_depth=3))
        assert res.neo4j_backed is False
        assert res.degraded is True
        assert "DEGRADED" in res.detail
    finally:
        db.close()
