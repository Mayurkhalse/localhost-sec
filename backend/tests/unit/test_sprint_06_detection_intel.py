"""
Sprint 06 Unit Tests:
- Detection rules (T1078, T1021, T1611), enable/disable audit log, and metrics
- Explainable RiskScoringEngine bounds and reproducibility
- ThreatIntelligenceService + ThreatIntelCache TTL, invalidation, and external fallback
- MITRE coverage matrix consistency
"""

import time
import httpx

from backend.app.aegis.detection_engine import DetectionEngine, TelemetryEvent
from backend.app.aegis.risk_scoring import RiskScoringEngine
from backend.app.ai_security.mitre_context import get_mitre_coverage_matrix
from backend.app.intelligence.cache import ThreatIntelCache
from backend.app.intelligence.provider import ConfiguredExternalIntelProvider, LocalDatasetIntelProvider
from backend.app.intelligence.service import ThreatIntelligenceService


def test_advanced_detection_rules_and_toggle_audit():
    eng = DetectionEngine()
    rules = {r["rule_id"]: r for r in eng.list_rules()}
    for rid in ("AEGIS-RULE-T1078", "AEGIS-RULE-T1021", "AEGIS-RULE-T1611"):
        assert rid in rules

    ev_1078 = TelemetryEvent(
        source_id="src-1",
        source_service="edge_gateway",
        target_service="auth_service",
        event_type="auth_event",
        metrics={"login_success": True, "prior_failed_logins": 7},
    )
    ev_1021 = TelemetryEvent(
        source_id="src-1",
        source_service="ci_runner",
        target_service="database",
        event_type="lateral_movement",
        metrics={"unauthorized_east_west": True},
    )
    ev_1611 = TelemetryEvent(
        source_id="src-1",
        source_service="app_container",
        target_service="host",
        event_type="container_stats",
        metrics={"cpu_pct": 97.5, "pids_count": 150},
    )

    assert any(r.rule_id == "AEGIS-RULE-T1078" and r.predicate(ev_1078) for r in eng._rules)
    assert any(r.rule_id == "AEGIS-RULE-T1021" and r.predicate(ev_1021) for r in eng._rules)
    assert any(r.rule_id == "AEGIS-RULE-T1611" and r.predicate(ev_1611) for r in eng._rules)

    assert eng.set_rule_enabled("AEGIS-RULE-T1078", False, actor="admin") is True
    assert len(eng.get_rule_audit_log()) == 1
    assert eng.get_metrics()["active_rules_count"] == eng.get_metrics()["total_rules_count"] - 1


def test_risk_scoring_reproducible_and_bounded():
    scorer = RiskScoringEngine()
    r1 = scorer.score_incident(
        "critical", 0.95, detection_count=3, distinct_techniques=2, target_service="database", intel_confidence=0.9
    )
    r2 = scorer.score_incident(
        "critical", 0.95, detection_count=3, distinct_techniques=2, target_service="database", intel_confidence=0.9
    )
    assert r1.total_score == r2.total_score
    assert 0.0 <= r1.total_score <= 100.0
    assert r1.priority_tier == "P1_CRITICAL"

    r_low = scorer.score_incident(
        "low", 0.2, detection_count=1, distinct_techniques=1, target_service="unknown_svc", intel_confidence=0.0
    )
    assert r_low.priority_tier == "P4_LOW"


def test_threat_intel_cache_ttl_and_external_fallback():
    cache = ThreatIntelCache(ttl_seconds=1, max_entries=16)

    def fail_handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": "unavailable"})

    ext = ConfiguredExternalIntelProvider(
        base_url="https://intel.example.invalid",
        api_key="test-key",
        client=httpx.Client(transport=httpx.MockTransport(fail_handler)),
    )
    svc = ThreatIntelligenceService(local_provider=LocalDatasetIntelProvider(), external_provider=ext, cache=cache)
    cache.invalidate("198.51.100.42", "ip")

    hit1 = svc.lookup("198.51.100.42", "ip")
    assert hit1.reputation == "malicious"
    assert hit1.cached is False

    hit2 = svc.lookup("198.51.100.42", "ip")
    assert hit2.cached is True
    assert cache.stats()["hits"] >= 1

    # Unknown indicator fails safe (unknown != safe)
    unk = svc.lookup("192.0.2.250", "ip")
    assert unk.reputation == "unknown"

    assert cache.invalidate("198.51.100.42", "ip") is True
    time.sleep(1.1)
    assert cache.get("198.51.100.42", "ip") is None


def test_mitre_coverage_matrix_matches_rules():
    matrix = get_mitre_coverage_matrix()
    tids = {m["technique_id"] for m in matrix}
    assert {"T1110", "T1190", "T1048", "T1499", "T1046", "T1078", "T1021", "T1611"}.issubset(tids)
