"""
Adaptive Defense Intelligence (Sprint 07 Phase 5).
Synthesizes context-aware 8-head defense recommendations from AEGIS incidents,
behavioral anomalies, attack graphs, and threat intelligence.
NEVER executes defenses directly: always routes through AEGIS -> DDPS Ω1-Ω5 -> Human Approval.
"""

import uuid
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.aegis.behavioral_detection import behavioral_engine
from backend.app.aegis.defense_state_machine import defense_state_machine
from backend.app.intelligence.service import intel_service
from backend.app.schemas.models import DefensiveActionProposal
from backend.db.models import AdaptiveDefenseRecommendation, InvestigationRecord, SecurityIncident


class AdaptiveDefenseRecommendationOutput(BaseModel):
    recommendation_id: str
    investigation_id: Optional[str] = None
    incident_id: Optional[str] = None
    proposed_action: Dict[str, int]
    supporting_evidence: List[str] = Field(default_factory=list)
    expected_security_benefit: str
    operational_impact: str
    confidence: float = Field(0.0, ge=0.0, le=1.0)
    false_positive_risk: str  # LOW | MEDIUM | HIGH
    reversibility: str  # FULL | PARTIAL
    required_permissions: List[str] = Field(default_factory=lambda: ["defense:propose", "approval:decide"])
    ddps_allowed: bool
    ddps_reasons: List[str] = Field(default_factory=list)
    requires_human_approval: bool = True
    approval_id: Optional[str] = None
    execution_id: Optional[str] = None
    defense_state: str
    rationale: str


class AdaptiveDefenseService:
    """Recommends and submits context-aware adaptive defenses via DDPS + Human Approval."""

    def recommend_and_propose(
        self,
        db: Session,
        incident_id: Optional[str] = None,
        investigation_id: Optional[str] = None,
        range_id: Optional[str] = None,
        submit_for_approval: bool = True,
    ) -> AdaptiveDefenseRecommendationOutput:
        inc: Optional[SecurityIncident] = None
        if incident_id:
            inc = db.query(SecurityIncident).filter_by(incident_id=uuid.UUID(incident_id)).first()
            if not inc:
                raise KeyError(f"Incident {incident_id} not found")

        inv: Optional[InvestigationRecord] = None
        if investigation_id:
            inv = db.query(InvestigationRecord).filter_by(investigation_id=uuid.UUID(investigation_id)).first()
            if not inv:
                raise KeyError(f"Investigation {investigation_id} not found")
            if not inc and inv.incident_id:
                inc = db.query(SecurityIncident).filter_by(incident_id=inv.incident_id).first()

        sev = (inc.severity if inc else (inv.authoritative_severity if inv else "medium")).lower()
        tech = (inc.technique_id if inc else "T1190").upper()
        src_id = inc.source_id if inc else (inv.target_entity if inv else "unknown")
        target_srv = inc.target_service if inc else (inv.target_entity if inv else "app_api")

        evidence_refs: List[str] = []
        if inc:
            evidence_refs.append(f"incident:{inc.incident_id}")
        if inv:
            evidence_refs.append(f"investigation:{inv.investigation_id}")

        intel_conf = 0.0
        try:
            intel = intel_service.lookup(src_id, indicator_type="ip")
            if intel.reputation in ("malicious", "suspicious"):
                intel_conf = intel.confidence
                evidence_refs.append(f"intel:{intel.indicator}({intel.reputation})")
        except ValueError:
            pass

        anoms = behavioral_engine.list_anomalies(db, limit=10)
        matching_anoms = [a for a in anoms if a["entity"] in (target_srv, src_id)]
        for a in matching_anoms[:3]:
            evidence_refs.append(f"anomaly:{a['anomaly_id']}")

        # Build bounded 8-head action vector based on MITRE technique & severity
        action_dict: Dict[str, int] = {
            "edge_rate_limit_level": 2 if sev in ("high", "critical") else 1,
            "auth_throttle_level": 2 if tech in ("T1110", "T1078") else 1,
            "workload_priority_level": 1,
            "segmentation_mode": 2 if tech in ("T1021", "T1611", "T1046") else 1,
            "connection_limit_level": 2 if tech in ("T1499", "T1021") else 1,
            "app_quota_level": 2 if tech == "T1190" else 1,
            "app_concurrency_level": 2 if tech in ("T1190", "T1611") else 1,
            "egress_limit_level": 2 if tech == "T1048" else 1,
        }
        proposal = DefensiveActionProposal(**action_dict)

        confidence = round(min(0.97, 0.55 + (0.2 if sev in ("high", "critical") else 0.05) + intel_conf * 0.2), 4)
        fp_risk = "LOW" if (intel_conf >= 0.7 or matching_anoms) else "MEDIUM"
        benefit = f"Mitigate {tech} activity targeting {target_srv} via bounded 8-head containment"
        impact = "Moderate rate/concurrency tightening on targeted service; reversible via policy rollback"
        rationale = (
            f"Adaptive defense for {tech} (severity={sev.upper()}, intel_conf={intel_conf:.2f}, "
            f"anomalies={len(matching_anoms)})"
        )

        approval_id: Optional[str] = None
        execution_id: Optional[str] = None
        ddps_allowed = True
        ddps_reasons: List[str] = []
        defense_state = "RECOMMENDED"

        if submit_for_approval:
            sm_res = defense_state_machine.propose_defense(
                db=db,
                proposed_action=proposal,
                incident_id=str(inc.incident_id) if inc else None,
                range_id=range_id,
                current_state={"error_rate": 0.02, "availability": 0.99},
                require_human_approval=True,
                approval_ttl_seconds=600,
            )
            ddps_allowed = bool(sm_res.get("ddps_approved", False))
            ddps_reasons = list(sm_res.get("ddps_reasons", []))
            approval_id = sm_res.get("approval_id")
            execution_id = sm_res.get("execution_id")
            defense_state = str(sm_res.get("state", "PENDING_APPROVAL"))

        rec_id = uuid.uuid4()
        db.add(
            AdaptiveDefenseRecommendation(
                recommendation_id=rec_id,
                investigation_id=inv.investigation_id if inv else None,
                incident_id=inc.incident_id if inc else None,
                proposed_action=action_dict,
                confidence=confidence,
                false_positive_risk=fp_risk,
                reversibility="FULL",
                ddps_allowed=ddps_allowed,
                requires_human_approval=True,
                approval_id=uuid.UUID(approval_id) if approval_id else None,
                rationale=rationale,
            )
        )
        db.commit()

        return AdaptiveDefenseRecommendationOutput(
            recommendation_id=str(rec_id),
            investigation_id=str(inv.investigation_id) if inv else None,
            incident_id=str(inc.incident_id) if inc else None,
            proposed_action=action_dict,
            supporting_evidence=evidence_refs,
            expected_security_benefit=benefit,
            operational_impact=impact,
            confidence=confidence,
            false_positive_risk=fp_risk,
            reversibility="FULL",
            ddps_allowed=ddps_allowed,
            ddps_reasons=ddps_reasons,
            requires_human_approval=True,
            approval_id=approval_id,
            execution_id=execution_id,
            defense_state=defense_state,
            rationale=rationale,
        )

    def list_recommendations(self, db: Session, limit: int = 50, offset: int = 0) -> List[Dict[str, Any]]:
        rows = (
            db.query(AdaptiveDefenseRecommendation)
            .order_by(AdaptiveDefenseRecommendation.created_at.desc())
            .offset(max(0, offset))
            .limit(max(1, min(200, limit)))
            .all()
        )
        return [
            {
                "recommendation_id": str(r.recommendation_id),
                "investigation_id": str(r.investigation_id) if r.investigation_id else None,
                "incident_id": str(r.incident_id) if r.incident_id else None,
                "proposed_action": dict(r.proposed_action or {}),
                "confidence": float(r.confidence),
                "false_positive_risk": r.false_positive_risk,
                "reversibility": r.reversibility,
                "ddps_allowed": r.ddps_allowed,
                "requires_human_approval": r.requires_human_approval,
                "approval_id": str(r.approval_id) if r.approval_id else None,
                "rationale": r.rationale,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]


adaptive_defense_service = AdaptiveDefenseService()
