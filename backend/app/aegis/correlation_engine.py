"""
AEGIS Correlation Engine (Feature C).
Deterministically groups detections into SecurityIncidents by (source, target, technique, time window),
manages incident lifecycle (OPEN -> INVESTIGATING -> CONTAINED -> RESOLVED -> REOPENED), and persists evidence links.
"""

import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.aegis.detection_engine import DetectionOutput
from backend.app.aegis.risk_scoring import risk_scorer
from backend.app.telemetry.redis_broker import broker
from backend.db.models import IncidentDetectionLink, SecurityIncident

SEVERITY_RANK = {"low": 1, "medium": 2, "high": 3, "critical": 4}


class IncidentStatus(str, Enum):
    OPEN = "OPEN"
    INVESTIGATING = "INVESTIGATING"
    CONTAINED = "CONTAINED"
    RESOLVED = "RESOLVED"
    REOPENED = "REOPENED"


VALID_INCIDENT_TRANSITIONS: Dict[IncidentStatus, set[IncidentStatus]] = {
    IncidentStatus.OPEN: {IncidentStatus.INVESTIGATING, IncidentStatus.CONTAINED, IncidentStatus.RESOLVED},
    IncidentStatus.INVESTIGATING: {IncidentStatus.CONTAINED, IncidentStatus.RESOLVED},
    IncidentStatus.CONTAINED: {IncidentStatus.RESOLVED, IncidentStatus.REOPENED},
    IncidentStatus.RESOLVED: {IncidentStatus.REOPENED},
    IncidentStatus.REOPENED: {IncidentStatus.INVESTIGATING, IncidentStatus.CONTAINED, IncidentStatus.RESOLVED},
}


class IncidentRecord(BaseModel):
    incident_id: str
    correlation_key: str
    source_id: str
    target_service: str
    technique_id: str
    severity: str
    status: str
    detection_count: int
    summary: str
    risk_score: float = 0.0
    priority_tier: str = "P3_MEDIUM"
    risk_breakdown: Optional[Dict[str, Any]] = None
    mitre_techniques: List[str] = Field(default_factory=list)


class CorrelationEngine:
    """Deterministic detection-to-incident correlation engine."""

    def __init__(self, window_seconds: int = 300) -> None:
        self.window_seconds = window_seconds

    def correlate(self, db: Session, detections: List[DetectionOutput]) -> List[IncidentRecord]:
        results: List[IncidentRecord] = []
        for det in detections:
            dt = datetime.fromisoformat(det.detected_at)
            window_id = int(dt.timestamp() // self.window_seconds)
            scope_id = det.scope_id.strip()
            corr_key = (
                f"{scope_id}:{det.source_id}:{det.target_service}:{det.technique_id}:{window_id}"
                if scope_id
                else f"{det.source_id}:{det.target_service}:{det.technique_id}:{window_id}"
            )

            incident = db.query(SecurityIncident).filter_by(correlation_key=corr_key).first()
            det_uuid = uuid.UUID(det.detection_id)

            if not incident:
                incident = SecurityIncident(
                    incident_id=uuid.uuid4(),
                    correlation_key=corr_key,
                    source_id=det.source_id,
                    target_service=det.target_service,
                    technique_id=det.technique_id,
                    severity=det.severity,
                    status=IncidentStatus.OPEN.value,
                    detection_count=1,
                    summary=det.explanation,
                )
                db.add(incident)
                db.flush()
            else:
                if not det.deduplicated:
                    incident.detection_count += 1
                if SEVERITY_RANK.get(det.severity, 0) > SEVERITY_RANK.get(incident.severity, 0):
                    incident.severity = det.severity
                if incident.status in (IncidentStatus.RESOLVED.value, IncidentStatus.CONTAINED.value):
                    incident.status = IncidentStatus.REOPENED.value
                incident.updated_at = datetime.now(timezone.utc)

            existing_link = (
                db.query(IncidentDetectionLink)
                .filter_by(incident_id=incident.incident_id, detection_id=det_uuid)
                .first()
            )
            if not existing_link:
                db.add(IncidentDetectionLink(incident_id=incident.incident_id, detection_id=det_uuid))

            db.commit()
            db.refresh(incident)

            distinct_techs = {
                str(r.technique_id)
                for r in db.query(SecurityIncident.technique_id).filter_by(source_id=incident.source_id).all()
            }
            risk = risk_scorer.score_incident(
                severity=incident.severity,
                confidence=det.confidence,
                detection_count=incident.detection_count,
                distinct_techniques=max(1, len(distinct_techs)),
                target_service=incident.target_service,
            )

            rec = IncidentRecord(
                incident_id=str(incident.incident_id),
                correlation_key=incident.correlation_key,
                source_id=incident.source_id,
                target_service=incident.target_service,
                technique_id=incident.technique_id,
                severity=incident.severity,
                status=incident.status,
                detection_count=incident.detection_count,
                summary=incident.summary,
                risk_score=risk.total_score,
                priority_tier=risk.priority_tier,
                risk_breakdown=risk.model_dump(),
                mitre_techniques=sorted(distinct_techs) or [incident.technique_id],
            )
            results.append(rec)
            broker.publish_event("aegis.incidents", {"event_type": "aegis.incident", "incident": rec.model_dump()})
        return results

    def transition_incident(self, db: Session, incident_id: str, target: IncidentStatus) -> IncidentRecord:
        inc = db.query(SecurityIncident).filter_by(incident_id=uuid.UUID(incident_id)).first()
        if not inc:
            raise KeyError(f"Incident {incident_id} not found")
        current = IncidentStatus(inc.status)
        if current != target and target not in VALID_INCIDENT_TRANSITIONS.get(current, set()):
            raise ValueError(f"Invalid incident transition: {current.value} -> {target.value}")
        inc.status = target.value
        inc.updated_at = datetime.now(timezone.utc)
        db.commit()
        return IncidentRecord(
            incident_id=str(inc.incident_id),
            correlation_key=inc.correlation_key,
            source_id=inc.source_id,
            target_service=inc.target_service,
            technique_id=inc.technique_id,
            severity=inc.severity,
            status=inc.status,
            detection_count=inc.detection_count,
            summary=inc.summary,
        )

    def correlate_attack_chain(self, db: Session, source_id: str, scope_id: Optional[str] = None) -> Dict[str, Any]:
        """Aggregates multi-stage incidents for a source/entity into an attack progression summary."""
        query = db.query(SecurityIncident).filter_by(source_id=source_id)
        rows = query.order_by(SecurityIncident.created_at.asc()).all()
        if scope_id:
            prefix = f"{scope_id.strip()}:"
            rows = [r for r in rows if r.correlation_key.startswith(prefix)]
        techniques = list(dict.fromkeys(str(r.technique_id) for r in rows))
        targets = list(dict.fromkeys(str(r.target_service) for r in rows))
        max_sev = "low"
        for r in rows:
            if SEVERITY_RANK.get(r.severity, 0) > SEVERITY_RANK.get(max_sev, 0):
                max_sev = r.severity
        total_dets = sum(int(r.detection_count) for r in rows)
        risk = risk_scorer.score_incident(
            severity=max_sev,
            confidence=0.9 if rows else 0.5,
            detection_count=max(1, total_dets),
            distinct_techniques=max(1, len(techniques)),
            target_service=targets[-1] if targets else "app_api",
        )
        return {
            "source_id": source_id,
            "incident_count": len(rows),
            "total_detections": total_dets,
            "techniques": techniques,
            "affected_entities": targets,
            "max_severity": max_sev,
            "risk_score": risk.total_score,
            "priority_tier": risk.priority_tier,
            "risk_breakdown": risk.model_dump(),
        }


correlation_engine = CorrelationEngine()
