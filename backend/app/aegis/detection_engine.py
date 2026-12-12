"""
AEGIS Detection Engine (Feature B).
Ingests, validates, and normalizes container/simulation telemetry, evaluates extensible
MITRE ATT&CK rules (T1110, T1190, T1048, T1499, T1046), deduplicates, and persists detections.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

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


@dataclass(frozen=True)
class DetectionRule:
    rule_id: str
    technique_id: str
    severity: str
    confidence: float
    predicate: Callable[[TelemetryEvent], bool]
    explanation_fn: Callable[[TelemetryEvent], str]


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
                predicate=lambda ev: (
                    ev.event_type == "edge_flood" or float(ev.metrics.get("rps", 0.0)) >= 500.0
                ),
                explanation_fn=lambda ev: f"Endpoint denial-of-service surge targeting {ev.target_service}",
            ),
            DetectionRule(
                rule_id="AEGIS-RULE-T1046",
                technique_id="T1046",
                severity="medium",
                confidence=0.88,
                predicate=lambda ev: ev.event_type in ("lateral_probe", "port_scan"),
                explanation_fn=lambda ev: f"Internal network service discovery from {ev.source_service} -> {ev.target_service}",
            ),
        ]
        self._dedup_cache: Dict[str, str] = {}

    def register_rule(self, rule: DetectionRule) -> None:
        self._rules.append(rule)

    def ingest_and_detect(self, db: Session, raw_event: Dict[str, Any]) -> List[DetectionOutput]:
        ev = TelemetryEvent(**raw_event)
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
            if not rule.predicate(ev):
                continue

            dedup_key = f"{ev.source_id}:{ev.target_service}:{rule.technique_id}:{rule.rule_id}:{bucket}"
            if dedup_key in self._dedup_cache:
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
            )
            outputs.append(out)
            broker.publish_event("aegis.detections", {"event_type": "aegis.detection", "detection": out.model_dump()})

        db.commit()
        return outputs


detection_engine = DetectionEngine()
