"""
Proactive Threat Hunting Engine (Sprint 07 Phase 1).
Supports IOC, MITRE ATT&CK, behavioral, historical, cross-source, attack-pattern,
asset-centric, and incident-related hunts with strict query/time bounds and scope isolation.
"""

import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.intelligence.service import intel_service
from backend.app.telemetry.redis_broker import broker
from backend.db.models import (
    AnomalyRecord,
    HuntRecord,
    HuntResultRecord,
    SecurityIncident,
    SecurityObservation,
    TechniqueDetection,
)

VALID_HUNT_TYPES = {
    "ioc",
    "mitre",
    "behavioral",
    "historical",
    "cross_source",
    "attack_pattern",
    "asset",
    "incident",
}
MAX_LOOKBACK_HOURS = 720  # 30 days
MAX_RESULTS_LIMIT = 200


class HuntRule(BaseModel):
    rule_id: str
    name: str
    hunt_type: str
    mitre_techniques: List[str] = Field(default_factory=list)
    description: str


class HuntEvidence(BaseModel):
    evidence_ref: str
    source_type: str
    entity: str
    technique_id: Optional[str] = None
    confidence: float = Field(0.0, ge=0.0, le=1.0)
    summary: str
    raw_evidence: Dict[str, Any] = Field(default_factory=dict)


class HuntResult(BaseModel):
    hunt_id: str
    hunt_type: str
    scope_id: Optional[str] = None
    initiated_by: str
    query_spec: Dict[str, Any] = Field(default_factory=dict)
    data_sources: List[str] = Field(default_factory=list)
    lookback_hours: int = 24
    status: str = "CREATED"
    match_count: int = 0
    confidence: float = 0.0
    mitre_techniques: List[str] = Field(default_factory=list)
    related_incident_ids: List[str] = Field(default_factory=list)
    duration_ms: float = 0.0
    evidence: List[HuntEvidence] = Field(default_factory=list)
    created_at: str
    executed_at: Optional[str] = None


class HuntQueryService:
    """Validates and normalizes hunt query parameters with strict complexity & time bounds."""

    def validate_query(
        self,
        hunt_type: str,
        query_spec: Dict[str, Any],
        lookback_hours: int = 24,
        limit: int = 50,
    ) -> tuple[str, Dict[str, Any], int, int]:
        norm_type = (hunt_type or "").strip().lower()
        if norm_type not in VALID_HUNT_TYPES:
            raise ValueError(f"Unsupported hunt_type '{hunt_type}'. Must be one of {sorted(VALID_HUNT_TYPES)}")
        if not isinstance(query_spec, dict):
            raise ValueError("query_spec must be a JSON object")
        if len(str(query_spec)) > 4096:
            raise ValueError("query_spec exceeds maximum payload size (4096 bytes)")
        if lookback_hours < 1 or lookback_hours > MAX_LOOKBACK_HOURS:
            raise ValueError(f"lookback_hours must be between 1 and {MAX_LOOKBACK_HOURS}")
        bounded_limit = max(1, min(MAX_RESULTS_LIMIT, int(limit)))
        clean_spec = {str(k)[:64]: v for k, v in list(query_spec.items())[:16]}
        return norm_type, clean_spec, int(lookback_hours), bounded_limit


class HuntExecutionService:
    """Executes bounded hunts against persisted AEGIS, anomaly, and threat-intel records."""

    def execute_query(
        self,
        db: Session,
        hunt_type: str,
        query_spec: Dict[str, Any],
        scope_id: Optional[str],
        lookback_hours: int,
        limit: int,
    ) -> tuple[List[HuntEvidence], List[str], List[str], List[str]]:
        cutoff = datetime.now(timezone.utc) - timedelta(hours=lookback_hours)
        evidence: List[HuntEvidence] = []
        techniques: List[str] = []
        incident_ids: List[str] = []
        sources: List[str] = []

        inc_q = db.query(SecurityIncident).filter(SecurityIncident.updated_at >= cutoff)
        if scope_id:
            inc_q = inc_q.filter(SecurityIncident.correlation_key.like(f"{scope_id.strip()}:%"))
        incidents = inc_q.order_by(SecurityIncident.updated_at.desc()).limit(limit).all()

        target_ioc = str(query_spec.get("indicator") or "").strip().lower()
        target_tech = str(query_spec.get("technique_id") or "").strip().upper()
        target_entity = str(query_spec.get("entity") or query_spec.get("asset") or "").strip().lower()
        target_inc_id = str(query_spec.get("incident_id") or "").strip()

        if hunt_type == "ioc" and target_ioc:
            sources.append("threat_intelligence")
            try:
                ind_type = str(query_spec.get("indicator_type") or "ip").strip().lower()
                intel = intel_service.lookup(target_ioc, indicator_type=ind_type)
                if intel.reputation != "unknown":
                    evidence.append(
                        HuntEvidence(
                            evidence_ref=f"intel:{intel.indicator}",
                            source_type="threat_intelligence",
                            entity=intel.indicator,
                            technique_id=intel.mitre_techniques[0] if intel.mitre_techniques else None,
                            confidence=intel.confidence,
                            summary=f"Threat intel {intel.reputation} ({intel.source}): {intel.detail}",
                            raw_evidence=intel.model_dump(),
                        )
                    )
                    techniques.extend(intel.mitre_techniques)
            except ValueError:
                pass

        sources.append("aegis_incidents")
        for inc in incidents:
            matched = False
            if hunt_type in ("historical", "cross_source", "attack_pattern"):
                matched = True
            elif hunt_type == "ioc" and target_ioc and target_ioc in (inc.source_id or "").lower():
                matched = True
            elif hunt_type == "mitre" and target_tech and (inc.technique_id or "").upper() == target_tech:
                matched = True
            elif hunt_type == "asset" and target_entity and target_entity in (inc.target_service or "").lower():
                matched = True
            elif hunt_type == "incident" and target_inc_id and str(inc.incident_id) == target_inc_id:
                matched = True

            if matched:
                incident_ids.append(str(inc.incident_id))
                techniques.append(str(inc.technique_id))
                evidence.append(
                    HuntEvidence(
                        evidence_ref=f"incident:{inc.incident_id}",
                        source_type="aegis_incident",
                        entity=inc.target_service,
                        technique_id=inc.technique_id,
                        confidence=0.9,
                        summary=f"[{inc.severity.upper()}] {inc.summary}",
                        raw_evidence={
                            "incident_id": str(inc.incident_id),
                            "source_id": inc.source_id,
                            "target_service": inc.target_service,
                            "status": inc.status,
                        },
                    )
                )

        if hunt_type in ("behavioral", "cross_source", "asset", "historical"):
            sources.append("behavioral_anomalies")
            anom_q = db.query(AnomalyRecord).filter(AnomalyRecord.detected_at >= cutoff)
            if scope_id:
                anom_q = anom_q.filter(AnomalyRecord.scope_id == scope_id.strip())
            if target_entity:
                anom_q = anom_q.filter(AnomalyRecord.entity.ilike(f"%{target_entity}%"))
            for a in anom_q.order_by(AnomalyRecord.detected_at.desc()).limit(limit).all():
                evidence.append(
                    HuntEvidence(
                        evidence_ref=f"anomaly:{a.anomaly_id}",
                        source_type="behavioral_anomaly",
                        entity=a.entity,
                        confidence=float(a.confidence),
                        summary=a.reason,
                        raw_evidence={
                            "metric": a.metric_name,
                            "baseline": float(a.baseline_value),
                            "observed": float(a.observed_value),
                            "deviation": float(a.deviation_score),
                        },
                    )
                )

        if hunt_type in ("mitre", "cross_source", "historical", "attack_pattern"):
            sources.append("aegis_detections")
            det_q = db.query(TechniqueDetection).filter(TechniqueDetection.detected_at >= cutoff)  # type: ignore[arg-type]
            if target_tech:
                det_q = det_q.filter_by(inferred_technique_id=target_tech)
            for d in det_q.order_by(TechniqueDetection.detected_at.desc()).limit(min(limit, 50)).all():
                if scope_id:
                    obs = (
                        db.query(SecurityObservation).filter_by(observation_id=d.evidence_event_ids[0]).first()
                        if d.evidence_event_ids
                        else None
                    )
                    if (
                        obs
                        and str((obs.raw_payload or {}).get("metrics", {}).get("range_id") or "") != scope_id.strip()
                    ):
                        continue
                techniques.append(str(d.inferred_technique_id))
                evidence.append(
                    HuntEvidence(
                        evidence_ref=f"detection:{d.detection_id}",
                        source_type="aegis_detection",
                        entity=d.detector_id,
                        technique_id=d.inferred_technique_id,
                        confidence=float(d.confidence),
                        summary=f"Rule {d.detector_id} matched {d.inferred_technique_id}",
                        raw_evidence={"detection_id": str(d.detection_id), "status": d.analyst_status},
                    )
                )

        dedup_ev = list({e.evidence_ref: e for e in evidence}.values())[:limit]
        return (
            dedup_ev,
            list(dict.fromkeys(techniques)),
            list(dict.fromkeys(incident_ids)),
            list(dict.fromkeys(sources)),
        )


class HuntHistoryService:
    """Retrieves persisted hunts and results with scope isolation and pagination."""

    def list_hunts(
        self, db: Session, scope_id: Optional[str] = None, limit: int = 50, offset: int = 0
    ) -> List[HuntResult]:
        q = db.query(HuntRecord)
        if scope_id:
            q = q.filter(HuntRecord.scope_id == scope_id.strip())
        rows = q.order_by(HuntRecord.created_at.desc()).offset(max(0, offset)).limit(max(1, min(200, limit))).all()
        return [self._to_model(db, r, include_evidence=False) for r in rows]

    def get_hunt(self, db: Session, hunt_id: str, scope_id: Optional[str] = None) -> Optional[HuntResult]:
        row = db.query(HuntRecord).filter_by(hunt_id=uuid.UUID(hunt_id)).first()
        if not row:
            return None
        if scope_id and row.scope_id and row.scope_id != scope_id.strip():
            raise PermissionError("Cross-range hunt access denied")
        return self._to_model(db, row, include_evidence=True)

    @staticmethod
    def _to_model(db: Session, row: HuntRecord, include_evidence: bool) -> HuntResult:
        ev_list: List[HuntEvidence] = []
        if include_evidence:
            res_rows = db.query(HuntResultRecord).filter_by(hunt_id=row.hunt_id).limit(MAX_RESULTS_LIMIT).all()
            ev_list = [
                HuntEvidence(
                    evidence_ref=r.evidence_ref,
                    source_type=r.source_type,
                    entity=r.entity,
                    technique_id=r.technique_id,
                    confidence=float(r.confidence),
                    summary=r.summary,
                    raw_evidence=dict(r.raw_evidence or {}),
                )
                for r in res_rows
            ]
        return HuntResult(
            hunt_id=str(row.hunt_id),
            hunt_type=row.hunt_type,
            scope_id=row.scope_id,
            initiated_by=row.initiated_by,
            query_spec=dict(row.query_spec or {}),
            data_sources=list(row.data_sources or []),
            lookback_hours=row.lookback_hours,
            status=row.status,
            match_count=row.match_count,
            confidence=float(row.confidence),
            mitre_techniques=list(row.mitre_techniques or []),
            related_incident_ids=list(row.related_incident_ids or []),
            duration_ms=float(row.duration_ms),
            evidence=ev_list,
            created_at=row.created_at.isoformat(),
            executed_at=row.executed_at.isoformat() if row.executed_at else None,
        )


class ThreatHuntingEngine:
    """Coordinates hunt creation, execution, persistence, and telemetry metrics."""

    def __init__(self) -> None:
        self.query_service = HuntQueryService()
        self.execution_service = HuntExecutionService()
        self.history_service = HuntHistoryService()
        self._builtin_rules = [
            HuntRule(
                rule_id="HUNT-IOC-001",
                name="Known Malicious IOC Sweep",
                hunt_type="ioc",
                mitre_techniques=["T1110", "T1078", "T1190"],
                description="Hunts ThreatIntel & AEGIS incidents for a specified malicious IP, domain, or hash.",
            ),
            HuntRule(
                rule_id="HUNT-MITRE-002",
                name="MITRE Technique Progression Sweep",
                hunt_type="mitre",
                mitre_techniques=["T1078", "T1021", "T1611"],
                description="Identifies detections and incidents linked to a specific MITRE ATT&CK technique.",
            ),
            HuntRule(
                rule_id="HUNT-BEHAV-003",
                name="Behavioral Anomaly Sweep",
                hunt_type="behavioral",
                mitre_techniques=["T1021", "T1611"],
                description="Queries statistical behavioral anomalies across entities within a scoped window.",
            ),
        ]
        self._metrics: Dict[str, Any] = {"hunts_created": 0, "hunts_executed": 0, "total_matches": 0}

    def create_hunt(
        self,
        db: Session,
        hunt_type: str,
        query_spec: Dict[str, Any],
        initiated_by: str,
        scope_id: Optional[str] = None,
        lookback_hours: int = 24,
        limit: int = 50,
    ) -> HuntResult:
        norm_type, clean_spec, hours, _ = self.query_service.validate_query(
            hunt_type, query_spec, lookback_hours=lookback_hours, limit=limit
        )
        rec = HuntRecord(
            hunt_id=uuid.uuid4(),
            hunt_type=norm_type,
            scope_id=scope_id.strip() if scope_id else None,
            initiated_by=initiated_by,
            query_spec=clean_spec,
            data_sources=[],
            lookback_hours=hours,
            status="CREATED",
        )
        db.add(rec)
        db.commit()
        db.refresh(rec)
        self._metrics["hunts_created"] += 1
        return self.history_service._to_model(db, rec, include_evidence=False)

    def execute_hunt(self, db: Session, hunt_id: str, scope_id: Optional[str] = None, limit: int = 50) -> HuntResult:
        t0 = time.monotonic()
        rec = db.query(HuntRecord).filter_by(hunt_id=uuid.UUID(hunt_id)).first()
        if not rec:
            raise KeyError(f"Hunt {hunt_id} not found")
        if scope_id and rec.scope_id and rec.scope_id != scope_id.strip():
            raise PermissionError("Cross-range hunt execution denied")

        bounded_limit = max(1, min(MAX_RESULTS_LIMIT, int(limit)))
        ev_list, techs, inc_ids, sources = self.execution_service.execute_query(
            db=db,
            hunt_type=rec.hunt_type,
            query_spec=dict(rec.query_spec or {}),
            scope_id=rec.scope_id,
            lookback_hours=rec.lookback_hours,
            limit=bounded_limit,
        )
        db.query(HuntResultRecord).filter_by(hunt_id=rec.hunt_id).delete()
        for ev in ev_list:
            db.add(
                HuntResultRecord(
                    result_id=uuid.uuid4(),
                    hunt_id=rec.hunt_id,
                    evidence_ref=ev.evidence_ref,
                    source_type=ev.source_type,
                    entity=ev.entity,
                    technique_id=ev.technique_id,
                    confidence=ev.confidence,
                    summary=ev.summary,
                    raw_evidence=ev.raw_evidence,
                )
            )

        dur_ms = round((time.monotonic() - t0) * 1000.0, 2)
        avg_conf = round(sum(e.confidence for e in ev_list) / len(ev_list), 4) if ev_list else 0.0
        rec.status = "COMPLETED"
        rec.match_count = len(ev_list)
        rec.confidence = avg_conf
        rec.mitre_techniques = techs
        rec.related_incident_ids = inc_ids
        rec.data_sources = sources
        rec.duration_ms = dur_ms
        rec.executed_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(rec)

        self._metrics["hunts_executed"] += 1
        self._metrics["total_matches"] += len(ev_list)
        broker.publish_event(
            "aegis.hunts",
            {"event_type": "aegis.hunt.completed", "hunt_id": str(rec.hunt_id), "match_count": rec.match_count},
        )
        return self.history_service._to_model(db, rec, include_evidence=True)

    def get_metrics(self) -> Dict[str, Any]:
        return dict(self._metrics)


threat_hunting_engine = ThreatHuntingEngine()
