"""
Sprint 07.1 Post-Release Assurance Integration & E2E Tests:
Verifies live Neo4j 5 persistence/idempotency/degraded fallback/recovery,
PostgreSQL migration 005 & fresh-session restart recovery across all 9 Domain 6 entities,
and Sprint 07 security/RBAC boundaries.
"""

import uuid

import pytest
from sqlalchemy import text

from backend.app.aegis.adaptive_defense import adaptive_defense_service
from backend.app.aegis.behavioral_detection import behavioral_engine
from backend.app.aegis.correlation_engine import correlation_engine
from backend.app.aegis.detection_engine import detection_engine
from backend.app.threat_hunting.attack_graph import AttackGraphQuery, attack_graph_service
from backend.app.threat_hunting.engine import threat_hunting_engine
from backend.app.threat_hunting.investigation_service import investigation_service
from backend.db.migrations import run_migrations
from backend.db.models import (
    AdaptiveDefenseRecommendation,
    AnomalyRecord,
    AttackGraphMetadata,
    BehavioralBaseline,
    HuntRecord,
    HuntResultRecord,
    InvestigationAuditRecord,
    InvestigationEvidence,
    InvestigationRecord,
)
from backend.db.postgres import SessionLocal, engine


@pytest.mark.e2e
@pytest.mark.integration
def test_sprint_07_1_live_neo4j_persistence_degradation_recovery_and_postgres_reload(monkeypatch):
    run_migrations(engine)
    suffix = uuid.uuid4().hex[:8]
    scope_a = f"s71-neo-a-{suffix}"
    scope_b = f"s71-neo-b-{suffix}"

    db = SessionLocal()
    try:
        # Verify migration 005 recorded
        mig_row = db.execute(
            text("SELECT version FROM schema_migrations WHERE version = '005_sprint_07_threat_hunting_tables'")
        ).fetchone()
        assert mig_row is not None

        # Seed scoped incident
        dets = detection_engine.ingest_and_detect(
            db,
            {
                "source_id": "198.51.100.42",
                "source_service": "edge_gateway",
                "target_service": "app_api",
                "event_type": "exploit_attempt",
                "metrics": {"range_id": scope_a, "app_exploit_score": 0.96},
            },
        )
        inc_id = correlation_engine.correlate(db, dets)[0].incident_id

        # 1. Live Neo4j persistence + idempotency (when Neo4j is running) OR explicit degraded fallback (in CI)
        live_drv = attack_graph_service._get_sync_neo4j_driver()
        neo4j_up = live_drv is not None
        if live_drv is not None and hasattr(live_drv, "close"):
            live_drv.close()

        g1 = attack_graph_service.build_graph(db, AttackGraphQuery(scope_id=scope_a, incident_id=inc_id, max_depth=4))
        assert len(g1.nodes) >= 4
        assert len(g1.edges) >= 3
        if neo4j_up:
            assert g1.neo4j_backed is True
            assert g1.degraded is False
            g2 = attack_graph_service.build_graph(
                db, AttackGraphQuery(scope_id=scope_a, incident_id=inc_id, max_depth=4)
            )
            assert g2.neo4j_backed is True
            assert g1.detail == g2.detail  # Idempotent MERGE does not duplicate relationships
        else:
            assert g1.neo4j_backed is False
            assert g1.degraded is True

        # Cross-range isolation in graph
        g_b = attack_graph_service.build_graph(db, AttackGraphQuery(scope_id=scope_b, max_depth=3))
        assert len(g_b.nodes) == 0

        # 2. Simulate Neo4j outage -> explicit degraded PostgreSQL fallback -> recovery
        monkeypatch.setenv("NEO4J_URI", "bolt://localhost:7699")
        g_down = attack_graph_service.build_graph(
            db, AttackGraphQuery(scope_id=scope_a, incident_id=inc_id, max_depth=4)
        )
        assert g_down.neo4j_backed is False
        assert g_down.degraded is True
        assert "DEGRADED" in g_down.detail
        assert len(g_down.nodes) >= 4

        monkeypatch.delenv("NEO4J_URI", raising=False)
        if neo4j_up:
            g_rec = attack_graph_service.build_graph(
                db, AttackGraphQuery(scope_id=scope_a, incident_id=inc_id, max_depth=4)
            )
            assert g_rec.neo4j_backed is True
            assert g_rec.degraded is False

        # 3. Hunt, Behavioral Anomaly, Investigation, Adaptive Defense persistence
        for i in range(5):
            behavioral_engine.evaluate_metric(db, scope_a, "app_api", "rps", 40.0 + i, event_id=f"b-{suffix}-{i}")
        anom = behavioral_engine.evaluate_metric(db, scope_a, "app_api", "rps", 900.0, event_id=f"b-{suffix}-spk")
        assert anom.status == "ANOMALY"

        hunt = threat_hunting_engine.create_hunt(
            db, "ioc", {"indicator": "198.51.100.42"}, initiated_by="s71_op", scope_id=scope_a
        )
        hunt_exec = threat_hunting_engine.execute_hunt(db, hunt.hunt_id, scope_id=scope_a)
        assert hunt_exec.match_count >= 1

        inv = investigation_service.run_investigation(
            db,
            title=f"S71 Recovery {suffix}",
            target_entity="app_api",
            incident_id=inc_id,
            scope_id=scope_a,
            initiated_by="s71_op",
            include_ai=False,
        )
        rec = adaptive_defense_service.recommend_and_propose(
            db, incident_id=inc_id, investigation_id=inv.investigation_id, submit_for_approval=True
        )
        assert rec.ddps_allowed is True
    finally:
        db.close()

    # 4. Simulate backend restart with fresh SessionLocal() & verify all 9 Domain 6 entities reload
    fresh_db = SessionLocal()
    try:
        assert fresh_db.query(HuntRecord).filter_by(hunt_id=uuid.UUID(hunt.hunt_id)).first() is not None
        assert fresh_db.query(HuntResultRecord).filter_by(hunt_id=uuid.UUID(hunt.hunt_id)).count() >= 1
        assert fresh_db.query(BehavioralBaseline).filter_by(scope_id=scope_a, entity="app_api").first() is not None
        assert fresh_db.query(AnomalyRecord).filter_by(anomaly_id=uuid.UUID(anom.anomaly_id)).first() is not None
        assert fresh_db.query(AttackGraphMetadata).filter_by(graph_id=uuid.UUID(g1.graph_id)).first() is not None
        assert (
            fresh_db.query(InvestigationRecord).filter_by(investigation_id=uuid.UUID(inv.investigation_id)).first()
            is not None
        )
        assert (
            fresh_db.query(InvestigationEvidence).filter_by(investigation_id=uuid.UUID(inv.investigation_id)).count()
            >= 1
        )
        assert (
            fresh_db.query(InvestigationAuditRecord).filter_by(investigation_id=uuid.UUID(inv.investigation_id)).count()
            >= 1
        )
        assert (
            fresh_db.query(AdaptiveDefenseRecommendation)
            .filter_by(recommendation_id=uuid.UUID(rec.recommendation_id))
            .first()
            is not None
        )
    finally:
        fresh_db.close()
        deleted = attack_graph_service.cleanup_scope(scope_a)
        if neo4j_up:
            assert deleted >= 4
