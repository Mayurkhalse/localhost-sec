"""
AEGIS Detection Engine (Feature B).
Ingests, validates, and normalizes container/simulation telemetry, evaluates extensible
MITRE ATT&CK rules (T1110, T1190, T1048, T1499, T1046), deduplicates, and persists detections.
"""

import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Deque, Dict, List, Optional

from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from backend.app.telemetry.redis_broker import broker
from backend.db.models import MitreTechnique, SecurityObservation, TechniqueDetection


class TelemetryEvent(BaseModel):
    source_id: str = Field(..., min_length=1, description="Range ID or Simulation Run ID")
    source_service: str = Field(..., min_length=1)
    target_service: str = Field(..., min_length=1)
    event_type: str = Field(..., min_length=1)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    run_id: Optional[str] = None
    metrics: Dict[str, Any] = Field(default_factory=dict)

    @field_validator("timestamp", mode="before")
    @classmethod
    def _ensure_tz(cls, v: Any) -> datetime:
        if isinstance(v, str):
            dt = datetime.fromisoformat(v.replace("Z", "+00:00"))
        elif isinstance(v, datetime):
            dt = v
        else:
            raise ValueError("Invalid timestamp format")
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


@dataclass
class DetectionRule:
    rule_id: str
    technique_id: str
    severity: str
    confidence: float
    predicate: Callable[[TelemetryEvent], bool]
    explanation_fn: Callable[[TelemetryEvent], str]
    name: str = ""
    version: str = "1.0"
    enabled: bool = True
    thresholds: Dict[str, float] = field(default_factory=dict)
    evidence_requirements: List[str] = field(default_factory=list)


class DetectionOutput(BaseModel):
    detection_id: str
    source_id: str
    source_service: str
    target_service: str
    technique_id: str
    severity: str
    confidence: float
    detected_at: str
    supporting_observation_id: str
    rule_id: str
    status: str
    explanation: str
    deduplicated: bool = False
    event_id: str = ""
    rule_name: str = ""
    rule_version: str = "1.0"
    source_domain: str = "aegis"
    affected_entity: str = ""
    dedup_key: str = ""
    scope_id: str = ""


class DetectionEngine:
    """Extensible rule-based telemetry detection engine supporting T1110, T1190, T1048, etc."""

    def __init__(self) -> None:
        self._rules: List[DetectionRule] = [
            DetectionRule(
                rule_id="AEGIS-RULE-T1110",
                technique_id="T1110",
                severity="high",
                confidence=0.92,
                predicate=lambda ev: (
                    ev.event_type in ("auth_failure_burst", "brute_force")
                    or float(ev.metrics.get("failed_logins", 0)) >= 10
                ),
                explanation_fn=lambda ev: (
                    f"Credential brute-force indicators on {ev.target_service} "
                    f"(failed_logins={ev.metrics.get('failed_logins', 'burst')})"
                ),
            ),
            DetectionRule(
                rule_id="AEGIS-RULE-T1190",
                technique_id="T1190",
                severity="critical",
                confidence=0.94,
                predicate=lambda ev: (
                    ev.event_type in ("exploit_attempt", "sqli_probe", "rce_payload")
                    or bool(ev.metrics.get("suspicious_payload", False))
                    or float(ev.metrics.get("app_exploit_score", 0.0)) >= 0.7
                ),
                explanation_fn=lambda ev: (
                    f"Public-facing application exploit indicators on {ev.target_service} "
                    f"(score={ev.metrics.get('app_exploit_score', 1.0)})"
                ),
            ),
            DetectionRule(
                rule_id="AEGIS-RULE-T1048",
                technique_id="T1048",
                severity="high",
                confidence=0.90,
                predicate=lambda ev: (
                    ev.event_type in ("egress_anomaly", "exfiltration_attempt")
                    or float(ev.metrics.get("egress_mb", 0.0)) >= 50.0
                ),
                explanation_fn=lambda ev: (
                    f"Abnormal outbound exfiltration volume from {ev.source_service} "
                    f"(egress_mb={ev.metrics.get('egress_mb', 'anomaly')})"
                ),
            ),
            DetectionRule(
                rule_id="AEGIS-RULE-T1499",
                technique_id="T1499",
                severity="medium",
                confidence=0.85,
                predicate=lambda ev: ev.event_type == "edge_flood" or float(ev.metrics.get("rps", 0.0)) >= 500.0,
                explanation_fn=lambda ev: f"Endpoint denial-of-service surge targeting {ev.target_service}",
            ),
            DetectionRule(
                rule_id="AEGIS-RULE-T1046",
                technique_id="T1046",
                severity="medium",
                confidence=0.88,
                predicate=lambda ev: ev.event_type in ("lateral_probe", "port_scan"),
                explanation_fn=lambda ev: (
                    f"Internal network service discovery from {ev.source_service} -> {ev.target_service}"
                ),
                name="Network Service Discovery",
                evidence_requirements=["event_type:lateral_probe|port_scan"],
            ),
            DetectionRule(
                rule_id="AEGIS-RULE-T1078",
                technique_id="T1078",
                severity="high",
                confidence=0.89,
                predicate=lambda ev: (
                    ev.event_type in ("suspicious_login", "impossible_travel")
                    or (
                        bool(ev.metrics.get("login_success", False))
                        and float(ev.metrics.get("prior_failed_logins", 0)) >= 5
                    )
                ),
                explanation_fn=lambda ev: (
                    f"Suspicious valid-account authentication on {ev.target_service} "
                    f"(prior_failed_logins={ev.metrics.get('prior_failed_logins', 0)})"
                ),
                name="Valid Accounts / Suspicious Login Pattern",
                thresholds={"prior_failed_logins": 5.0},
                evidence_requirements=["login_success+prior_failed_logins|suspicious_login"],
            ),
            DetectionRule(
                rule_id="AEGIS-RULE-T1021",
                technique_id="T1021",
                severity="high",
                confidence=0.87,
                predicate=lambda ev: (
                    ev.event_type in ("unusual_internal_conn", "lateral_movement")
                    or bool(ev.metrics.get("unauthorized_east_west", False))
                ),
                explanation_fn=lambda ev: (
                    f"Unusual east-west remote service connection from {ev.source_service} -> {ev.target_service}"
                ),
                name="Remote Services / Lateral Connection",
                evidence_requirements=["unauthorized_east_west|lateral_movement"],
            ),
            DetectionRule(
                rule_id="AEGIS-RULE-T1611",
                technique_id="T1611",
                severity="critical",
                confidence=0.91,
                predicate=lambda ev: (
                    ev.event_type in ("container_anomaly", "container_escape_probe")
                    or (float(ev.metrics.get("cpu_pct", 0.0)) >= 95.0 and float(ev.metrics.get("pids_count", 0)) >= 120)
                ),
                explanation_fn=lambda ev: (
                    f"Abnormal container activity / resource pressure on {ev.source_service} "
                    f"(cpu_pct={ev.metrics.get('cpu_pct', 'n/a')}, pids={ev.metrics.get('pids_count', 'n/a')})"
                ),
                name="Container Escape / Resource Anomaly",
                thresholds={"cpu_pct": 95.0, "pids_count": 120.0},
                evidence_requirements=["container_escape_probe|cpu_pct+pids_count"],
            ),
        ]
        self._dedup_cache: Dict[str, str] = {}
        self._rule_lock = threading.Lock()
        self._rule_audit_log: Deque[Dict[str, Any]] = deque(maxlen=200)
        self._latencies_ms: Deque[float] = deque(maxlen=200)
        self._metrics: Dict[str, int] = {
            "events_ingested": 0,
            "events_rejected": 0,
            "detections_total": 0,
            "duplicate_detections": 0,
        }

    def register_rule(self, rule: DetectionRule) -> None:
        with self._rule_lock:
            if any(existing.rule_id == rule.rule_id for existing in self._rules):
                raise ValueError(f"Duplicate detection rule_id '{rule.rule_id}' cannot overwrite existing rule")
            self._rules.append(rule)

    def set_rule_enabled(self, rule_id: str, enabled: bool, actor: str = "system") -> bool:
        with self._rule_lock:
            for r in self._rules:
                if r.rule_id == rule_id:
                    prev = r.enabled
                    r.enabled = bool(enabled)
                    self._rule_audit_log.append(
                        {
                            "rule_id": rule_id,
                            "actor": actor,
                            "from_enabled": prev,
                            "to_enabled": bool(enabled),
                            "version": r.version,
                            "recorded_at": datetime.now(timezone.utc).isoformat(),
                        }
                    )
                    return True
            return False

    def list_rules(self) -> List[Dict[str, Any]]:
        return [
            {
                "rule_id": r.rule_id,
                "name": r.name or r.rule_id,
                "technique_id": r.technique_id,
                "severity": r.severity,
                "confidence": r.confidence,
                "version": r.version,
                "enabled": r.enabled,
                "thresholds": dict(r.thresholds),
                "evidence_requirements": list(r.evidence_requirements),
            }
            for r in self._rules
        ]

    def get_rule_audit_log(self) -> List[Dict[str, Any]]:
        return list(self._rule_audit_log)

    def get_metrics(self) -> Dict[str, Any]:
        lats = list(self._latencies_ms)
        return {
            **self._metrics,
            "mean_detection_latency_ms": round(sum(lats) / len(lats), 3) if lats else 0.0,
            "active_rules_count": sum(1 for r in self._rules if r.enabled),
            "total_rules_count": len(self._rules),
        }

    def ingest_and_detect(self, db: Session, raw_event: Dict[str, Any]) -> List[DetectionOutput]:
        t0 = time.monotonic()
        try:
            ev = TelemetryEvent(**raw_event)
        except Exception:
            self._metrics["events_rejected"] += 1
            raise
        self._metrics["events_ingested"] += 1
        src_domain = str(ev.metrics.get("source_type") or "aegis")
        corr_id = uuid.uuid4()
        run_uuid = uuid.UUID(ev.run_id) if ev.run_id else None

        obs = SecurityObservation(
            event_id=uuid.uuid4(),
            run_id=run_uuid,
            correlation_id=corr_id,
            observed_at=ev.timestamp,
            source=ev.source_service,
            event_type=ev.event_type,
            target_service=ev.target_service,
            source_identity=ev.source_id,
            severity="medium",
            confidence=1.0,
            metadata_json=ev.metrics,
        )
        db.add(obs)
        db.flush()

        outputs: List[DetectionOutput] = []
        bucket = int(ev.timestamp.timestamp() // 60)

        for rule in self._rules:
            if not rule.enabled or not rule.predicate(ev):
                continue

            dedup_key = f"{ev.source_id}:{ev.target_service}:{rule.technique_id}:{rule.rule_id}:{bucket}"
            if dedup_key in self._dedup_cache:
                self._metrics["duplicate_detections"] += 1
                existing_id = self._dedup_cache[dedup_key]
                outputs.append(
                    DetectionOutput(
                        detection_id=existing_id,
                        source_id=ev.source_id,
                        source_service=ev.source_service,
                        target_service=ev.target_service,
                        technique_id=rule.technique_id,
                        severity=rule.severity,
                        confidence=rule.confidence,
                        detected_at=ev.timestamp.isoformat(),
                        supporting_observation_id=str(obs.event_id),
                        rule_id=rule.rule_id,
                        status="deduplicated",
                        explanation=rule.explanation_fn(ev),
                        deduplicated=True,
                        event_id=str(obs.event_id),
                        rule_name=rule.name or rule.rule_id,
                        rule_version=rule.version,
                        source_domain=src_domain,
                        affected_entity=ev.target_service,
                        dedup_key=dedup_key,
                        scope_id=str(ev.metrics.get("tenant_id") or ev.metrics.get("range_id") or "").strip(),
                    )
                )
                continue

            if not db.query(MitreTechnique).filter_by(technique_id=rule.technique_id).first():
                db.add(
                    MitreTechnique(
                        technique_id=rule.technique_id,
                        name=f"MITRE {rule.technique_id}",
                        tactics=[],
                        platforms=["Linux", "Containers"],
                        is_subtechnique=False,
                        mitre_url=f"https://attack.mitre.org/techniques/{rule.technique_id}/",
                    )
                )
                db.flush()

            det_id = uuid.uuid4()
            det = TechniqueDetection(
                detection_id=det_id,
                run_id=run_uuid,
                correlation_id=corr_id,
                inferred_technique_id=rule.technique_id,
                detector_id=rule.rule_id,
                detected_at=ev.timestamp,
                confidence=rule.confidence,
                evidence_event_ids=[str(obs.event_id)],
                analyst_status="unreviewed",
            )
            db.add(det)
            db.flush()
            self._dedup_cache[dedup_key] = str(det_id)

            out = DetectionOutput(
                detection_id=str(det_id),
                source_id=ev.source_id,
                source_service=ev.source_service,
                target_service=ev.target_service,
                technique_id=rule.technique_id,
                severity=rule.severity,
                confidence=rule.confidence,
                detected_at=ev.timestamp.isoformat(),
                supporting_observation_id=str(obs.event_id),
                rule_id=rule.rule_id,
                status="new",
                explanation=rule.explanation_fn(ev),
                deduplicated=False,
                event_id=str(obs.event_id),
                rule_name=rule.name or rule.rule_id,
                rule_version=rule.version,
                source_domain=src_domain,
                affected_entity=ev.target_service,
                dedup_key=dedup_key,
                scope_id=str(ev.metrics.get("tenant_id") or ev.metrics.get("range_id") or "").strip(),
            )
            self._metrics["detections_total"] += 1
            outputs.append(out)
            broker.publish_event("aegis.detections", {"event_type": "aegis.detection", "detection": out.model_dump()})

        db.commit()
        self._latencies_ms.append(round((time.monotonic() - t0) * 1000.0, 3))
        return outputs


detection_engine = DetectionEngine()
