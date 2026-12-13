"""
Scoped Security Context Builder for Domain C.
Collects authorized, incident-scoped AEGIS, Domain A, and Domain B evidence,
redacts secrets, enforces size bounds, and tracks valid evidence IDs.
"""

import re
import uuid
from typing import Any, Dict, List, Optional, Set

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.ai_security.mitre_context import get_mitre_context
from backend.db.models import (
    ActionApproval,
    CyberRange,
    CyberRangeContainer,
    DefenseExecutionRecord,
    IncidentDetectionLink,
    SecurityIncident,
    SecurityObservation,
    TechniqueDetection,
)

_SECRET_RE = re.compile(
    r"(bearer\s+[A-Za-z0-9._-]+|password\s*[:=]\s*\S+|api[_-]?key\s*[:=]\s*\S+|AIza[0-9A-Za-z_-]{20,})",
    re.IGNORECASE,
)


def scrub_sensitive_text(text: str) -> str:
    return _SECRET_RE.sub("[REDACTED]", text)


class ContextEvidenceRef(BaseModel):
    evidence_id: str
    evidence_type: str  # "detection" | "observation" | "approval" | "defense_execution" | "cyber_range"
    source: str
    timestamp: str
    summary: str
    raw_fields: Dict[str, Any] = Field(default_factory=dict)


class ScopedSecurityContext(BaseModel):
    incident_id: str
    source_id: str
    target_service: str
    incident_status: str
    deterministic_severity: str
    observed_techniques: List[str] = Field(default_factory=list)
    evidence_items: List[ContextEvidenceRef] = Field(default_factory=list)
    valid_evidence_ids: Set[str] = Field(default_factory=set)
    mitre_reference: Dict[str, Any] = Field(default_factory=dict)
    cyber_range_state: Optional[Dict[str, Any]] = None
    defense_history: List[Dict[str, Any]] = Field(default_factory=list)
    risk_score: Optional[Dict[str, Any]] = None
    intel_enrichment: List[Dict[str, Any]] = Field(default_factory=list)
    max_items_applied: int = 25


class SecurityContextBuilder:
    """Builds bounded, secret-scrubbed, authorization-scoped security context."""

    def __init__(self, max_evidence_items: int = 25) -> None:
        self.max_evidence_items = max_evidence_items

    def build_for_incident(self, db: Session, incident_id: str) -> ScopedSecurityContext:
        inc_uuid = uuid.UUID(incident_id)
        incident = db.query(SecurityIncident).filter_by(incident_id=inc_uuid).first()
        if not incident:
            raise KeyError(f"Incident {incident_id} not found")

        evidence_items: List[ContextEvidenceRef] = []
        valid_ids: Set[str] = set()
        observed_techniques: Set[str] = {incident.technique_id}

        # 1. Linked AEGIS detections & observations
        links = db.query(IncidentDetectionLink).filter_by(incident_id=inc_uuid).limit(self.max_evidence_items).all()
        for lnk in links:
            det = db.query(TechniqueDetection).filter_by(detection_id=lnk.detection_id).first()
            if not det:
                continue
            det_id = str(det.detection_id)
            valid_ids.add(det_id)
            observed_techniques.add(str(det.inferred_technique_id))
            evidence_items.append(
                ContextEvidenceRef(
                    evidence_id=det_id,
                    evidence_type="detection",
                    source=str(det.detector_id),
                    timestamp=det.detected_at.isoformat() if det.detected_at else "",
                    summary=f"Technique {det.inferred_technique_id} detected (confidence={float(det.confidence):.2f})",
                    raw_fields={"technique_id": str(det.inferred_technique_id), "confidence": float(det.confidence)},
                )
            )
            ev_ids_list: List[Any] = list(det.evidence_event_ids) if isinstance(det.evidence_event_ids, list) else []
            for obs_id_str in ev_ids_list[:2]:
                try:
                    obs = db.query(SecurityObservation).filter_by(event_id=uuid.UUID(str(obs_id_str))).first()
                except ValueError:
                    obs = None
                if obs and len(evidence_items) < self.max_evidence_items:
                    oid = str(obs.event_id)
                    valid_ids.add(oid)
                    clean_meta = {k: scrub_sensitive_text(str(v))[:200] for k, v in (obs.metadata_json or {}).items()}
                    evidence_items.append(
                        ContextEvidenceRef(
                            evidence_id=oid,
                            evidence_type="observation",
                            source=str(obs.source),
                            timestamp=obs.observed_at.isoformat() if obs.observed_at else "",
                            summary=scrub_sensitive_text(f"{obs.event_type} targeting {obs.target_service}"),
                            raw_fields=clean_meta,
                        )
                    )

        # 2. Scoped Defense & Approval History (Domain A/DDPS/Approvals)
        defense_history: List[Dict[str, Any]] = []
        execs = db.query(DefenseExecutionRecord).filter_by(incident_id=inc_uuid).limit(10).all()
        for ex in execs:
            eid = str(ex.execution_id)
            valid_ids.add(eid)
            defense_history.append(
                {
                    "execution_id": eid,
                    "state": ex.state,
                    "ddps_approved": ex.ddps_approved,
                    "proposed_action": ex.proposed_action,
                }
            )
        approvals = db.query(ActionApproval).filter_by(incident_id=inc_uuid).limit(10).all()
        for app in approvals:
            valid_ids.add(str(app.approval_id))

        # 3. Scoped Domain B Cyber-Range Context (if source_id is a valid CyberRange UUID)
        range_ctx: Optional[Dict[str, Any]] = None
        try:
            rng_uuid = uuid.UUID(incident.source_id)
            rng = db.query(CyberRange).filter_by(range_id=rng_uuid).first()
            if rng:
                containers = db.query(CyberRangeContainer).filter_by(range_id=rng_uuid).all()
                rid = str(rng.range_id)
                valid_ids.add(rid)
                range_ctx = {
                    "range_id": rid,
                    "state": rng.state,
                    "isolation_mode": rng.isolation_mode,
                    "containers": [
                        {"role": c.service_role, "health": c.health_status, "state": c.state} for c in containers
                    ],
                }
        except ValueError:
            range_ctx = None

        from backend.app.aegis.risk_scoring import risk_scorer
        from backend.app.intelligence.service import intel_service

        tech_list = sorted(observed_techniques)
        intel_items: List[Dict[str, Any]] = []
        seen_ind: Set[str] = set()
        for ev_item in evidence_items[: self.max_evidence_items]:
            for key_name, ind_type in (
                ("source_ip", "ip"),
                ("dest_ip", "ip"),
                ("domain", "domain"),
                ("file_hash", "hash"),
            ):
                val = ev_item.raw_fields.get(key_name)
                if isinstance(val, str) and val.strip() and val.strip().lower() not in seen_ind:
                    seen_ind.add(val.strip().lower())
                    intel_items.append(intel_service.lookup(val.strip(), ind_type).model_dump())

        max_intel_conf = max((float(i.get("confidence", 0.0)) for i in intel_items), default=0.0)
        risk = risk_scorer.score_incident(
            severity=incident.severity,
            confidence=0.9,
            detection_count=max(1, int(incident.detection_count)),
            distinct_techniques=max(1, len(tech_list)),
            target_service=incident.target_service,
            intel_confidence=max_intel_conf,
        )

        return ScopedSecurityContext(
            incident_id=str(incident.incident_id),
            source_id=incident.source_id,
            target_service=incident.target_service,
            incident_status=incident.status,
            deterministic_severity=incident.severity.upper(),
            observed_techniques=tech_list,
            evidence_items=evidence_items[: self.max_evidence_items],
            valid_evidence_ids=valid_ids,
            mitre_reference=get_mitre_context(tech_list),
            cyber_range_state=range_ctx,
            defense_history=defense_history,
            risk_score=risk.model_dump(),
            intel_enrichment=intel_items,
            max_items_applied=self.max_evidence_items,
        )
