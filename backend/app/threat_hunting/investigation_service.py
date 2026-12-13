"""
Cross-Domain Security Investigation Service (Sprint 07 Phase 4).
Unifies Domain A, Domain B, AEGIS detections/anomalies, Threat Intelligence,
Proactive Hunts, Attack Graph, and Domain C AI enrichment while strictly separating
confirmed facts from AI hypotheses.
"""

import time
import uuid
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.aegis.behavioral_detection import behavioral_engine
from backend.app.aegis.risk_scoring import risk_scorer
from backend.app.ai_security.service import ai_security_service
from backend.app.intelligence.service import intel_service
from backend.app.threat_hunting.attack_graph import AttackGraphQuery, attack_graph_service
from backend.app.threat_hunting.engine import threat_hunting_engine
from backend.db.models import (
    InvestigationAuditRecord,
    InvestigationEvidence,
    InvestigationRecord,
    SecurityIncident,
)


class InvestigationReport(BaseModel):
    investigation_id: str
    title: str
    scope_id: Optional[str] = None
    incident_id: Optional[str] = None
    target_entity: str
    initiated_by: str
    status: str
    authoritative_severity: str
    risk_score: float
    attack_stages: List[str] = Field(default_factory=list)
    confirmed_evidence: List[Dict[str, Any]] = Field(default_factory=list)
    correlated_evidence: List[Dict[str, Any]] = Field(default_factory=list)
    external_intelligence: List[Dict[str, Any]] = Field(default_factory=list)
    ai_hypotheses: List[Dict[str, Any]] = Field(default_factory=list)
    unverified_assumptions: List[str] = Field(default_factory=list)
    attack_graph: Optional[Dict[str, Any]] = None
    recommended_next_steps: List[str] = Field(default_factory=list)
    duration_ms: float = 0.0
    created_at: str


class InvestigationService:
    """Orchestrates end-to-end evidence-grounded investigations with immutable audit entries."""

    def run_investigation(
        self,
        db: Session,
        title: str,
        target_entity: str,
        initiated_by: str,
        incident_id: Optional[str] = None,
        scope_id: Optional[str] = None,
        include_ai: bool = True,
    ) -> InvestigationReport:
        t0 = time.monotonic()
        scope = scope_id.strip() if scope_id else "default"
        inc: Optional[SecurityIncident] = None
        if incident_id:
            inc = db.query(SecurityIncident).filter_by(incident_id=uuid.UUID(incident_id)).first()
            if not inc:
                raise KeyError(f"Incident {incident_id} not found")
            if scope_id and not inc.correlation_key.startswith(f"{scope}:"):
                raise PermissionError("Cross-range incident investigation denied")

        auth_sev = inc.severity if inc else "medium"
        source_val = inc.source_id if inc else target_entity
        target_srv = inc.target_service if inc else target_entity

        confirmed: List[Dict[str, Any]] = []
        correlated: List[Dict[str, Any]] = []
        ext_intel: List[Dict[str, Any]] = []
        ai_hyps: List[Dict[str, Any]] = []
        assumptions: List[str] = []
        stages: List[str] = []

        if inc:
            confirmed.append(
                {
                    "ref": f"incident:{inc.incident_id}",
                    "summary": inc.summary,
                    "technique_id": inc.technique_id,
                    "severity": inc.severity,
                    "detection_count": inc.detection_count,
                }
            )
            stages.append(inc.technique_id)

        # Threat intelligence enrichment (explicitly separated from confirmed events)
        try:
            ind_type = "domain" if ("." in source_val and not source_val[0].isdigit()) else "ip"
            intel = intel_service.lookup(source_val, indicator_type=ind_type)
            ext_intel.append(intel.model_dump())
            intel_conf = intel.confidence if intel.reputation in ("malicious", "suspicious") else 0.0
        except ValueError:
            intel_conf = 0.0

        # Execute scoped hunt
        hunt = threat_hunting_engine.create_hunt(
            db=db,
            hunt_type="asset" if not inc else "incident",
            query_spec={"entity": target_srv, "incident_id": str(inc.incident_id)} if inc else {"entity": target_srv},
            initiated_by=initiated_by,
            scope_id=scope if scope != "default" else None,
        )
        hunt_res = threat_hunting_engine.execute_hunt(db, hunt.hunt_id)
        for ev in hunt_res.evidence:
            correlated.append(ev.model_dump())

        # Behavioral anomalies for entity
        anoms = behavioral_engine.list_anomalies(db, scope_id=scope if scope != "default" else None, limit=10)
        for a in anoms:
            if a["entity"] == target_srv or a["entity"] == source_val:
                correlated.append({"ref": f"anomaly:{a['anomaly_id']}", **a})

        # Attack graph
        graph = attack_graph_service.build_graph(
            db,
            AttackGraphQuery(
                scope_id=scope,
                incident_id=str(inc.incident_id) if inc else None,
                source_id=source_val if not inc else None,
                max_depth=3,
            ),
        )
        if graph.degraded:
            assumptions.append("Neo4j unavailable; attack graph constructed from PostgreSQL evidence only.")

        # Optional Domain C AI hypothesis enrichment (never changes authoritative severity)
        if include_ai and inc:
            ai_res = ai_security_service.analyze_incident(db, str(inc.incident_id))
            ai_hyps.append(
                {
                    "reasoning_id": ai_res.reasoning_id,
                    "origin": ai_res.model_metadata.origin.value,
                    "summary": ai_res.summary,
                    "confidence": ai_res.threat_assessment.confidence,
                    "ai_suggested_actions": [a.model_dump() for a in ai_res.recommended_actions],
                }
            )
            assumptions.extend(ai_res.uncertainties)

        risk = risk_scorer.score_incident(
            severity=auth_sev,
            confidence=0.9 if confirmed else 0.5,
            detection_count=max(1, inc.detection_count if inc else len(correlated)),
            distinct_techniques=max(1, len(set(stages))),
            target_service=target_srv,
            intel_confidence=intel_conf,
        )

        inv_id = uuid.uuid4()
        report_payload = {
            "confirmed_evidence": confirmed,
            "correlated_evidence": correlated,
            "external_intelligence": ext_intel,
            "ai_hypotheses": ai_hyps,
            "unverified_assumptions": assumptions,
            "attack_graph_id": graph.graph_id,
        }
        rec = InvestigationRecord(
            investigation_id=inv_id,
            title=title[:255],
            scope_id=scope,
            incident_id=inc.incident_id if inc else None,
            target_entity=target_srv,
            initiated_by=initiated_by,
            status="COMPLETED",
            authoritative_severity=auth_sev,
            risk_score=risk.total_score,
            attack_stages=list(dict.fromkeys(stages)),
            report_payload=report_payload,
        )
        db.add(rec)
        db.flush()

        for c in confirmed:
            db.add(
                InvestigationEvidence(
                    item_id=uuid.uuid4(),
                    investigation_id=inv_id,
                    category="CONFIRMED",
                    source_ref=str(c.get("ref", "incident")),
                    summary=str(c.get("summary", ""))[:512],
                    confidence=0.95,
                )
            )
        for h in ai_hyps:
            db.add(
                InvestigationEvidence(
                    item_id=uuid.uuid4(),
                    investigation_id=inv_id,
                    category="AI_HYPOTHESIS",
                    source_ref=str(h.get("reasoning_id", "ai")),
                    summary=str(h.get("summary", ""))[:512],
                    confidence=float(h.get("confidence", 0.5)),
                )
            )
        db.add(
            InvestigationAuditRecord(
                audit_id=uuid.uuid4(),
                investigation_id=inv_id,
                actor=initiated_by,
                action="INVESTIGATION_COMPLETED",
                detail=f"Completed investigation on {target_srv} (severity={auth_sev}, risk={risk.total_score})",
            )
        )
        db.commit()
        db.refresh(rec)

        next_steps = [
            "Review confirmed evidence and attack graph paths",
            "Evaluate adaptive defense recommendation through DDPS Ω1-Ω5 and Human Approval",
        ]
        return InvestigationReport(
            investigation_id=str(inv_id),
            title=rec.title,
            scope_id=scope,
            incident_id=str(inc.incident_id) if inc else None,
            target_entity=target_srv,
            initiated_by=initiated_by,
            status=rec.status,
            authoritative_severity=auth_sev,
            risk_score=float(rec.risk_score),
            attack_stages=list(rec.attack_stages or []),
            confirmed_evidence=confirmed,
            correlated_evidence=correlated,
            external_intelligence=ext_intel,
            ai_hypotheses=ai_hyps,
            unverified_assumptions=assumptions,
            attack_graph=graph.model_dump(),
            recommended_next_steps=next_steps,
            duration_ms=round((time.monotonic() - t0) * 1000.0, 2),
            created_at=rec.created_at.isoformat(),
        )

    def list_investigations(
        self, db: Session, scope_id: Optional[str] = None, limit: int = 50, offset: int = 0
    ) -> List[Dict[str, Any]]:
        q = db.query(InvestigationRecord)
        if scope_id:
            q = q.filter(InvestigationRecord.scope_id == scope_id.strip())
        rows = (
            q.order_by(InvestigationRecord.created_at.desc())
            .offset(max(0, offset))
            .limit(max(1, min(200, limit)))
            .all()
        )
        return [
            {
                "investigation_id": str(r.investigation_id),
                "title": r.title,
                "scope_id": r.scope_id,
                "incident_id": str(r.incident_id) if r.incident_id else None,
                "target_entity": r.target_entity,
                "initiated_by": r.initiated_by,
                "status": r.status,
                "authoritative_severity": r.authoritative_severity,
                "risk_score": float(r.risk_score),
                "attack_stages": list(r.attack_stages or []),
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]

    def get_investigation(self, db: Session, investigation_id: str, scope_id: Optional[str] = None) -> Dict[str, Any]:
        r = db.query(InvestigationRecord).filter_by(investigation_id=uuid.UUID(investigation_id)).first()
        if not r:
            raise KeyError(f"Investigation {investigation_id} not found")
        if scope_id and r.scope_id and r.scope_id != scope_id.strip():
            raise PermissionError("Cross-range investigation access denied")
        audits = (
            db.query(InvestigationAuditRecord)
            .filter_by(investigation_id=r.investigation_id)
            .order_by(InvestigationAuditRecord.recorded_at.asc())
            .all()
        )
        return {
            "investigation_id": str(r.investigation_id),
            "title": r.title,
            "scope_id": r.scope_id,
            "incident_id": str(r.incident_id) if r.incident_id else None,
            "target_entity": r.target_entity,
            "initiated_by": r.initiated_by,
            "status": r.status,
            "authoritative_severity": r.authoritative_severity,
            "risk_score": float(r.risk_score),
            "attack_stages": list(r.attack_stages or []),
            "report_payload": dict(r.report_payload or {}),
            "audit_log": [
                {
                    "audit_id": str(a.audit_id),
                    "actor": a.actor,
                    "action": a.action,
                    "detail": a.detail,
                    "recorded_at": a.recorded_at.isoformat(),
                }
                for a in audits
            ],
            "created_at": r.created_at.isoformat(),
        }


investigation_service = InvestigationService()
