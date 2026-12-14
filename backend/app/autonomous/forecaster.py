"""
Attack Progression Forecaster (Sprint 11).
Consumes persisted AEGIS incidents, detections, threat intelligence, behavioral anomalies,
and attack graph evidence to forecast plausible next MITRE ATT&CK techniques.
Always labels forecasts as PREDICTED with explicit missing-evidence & uncertainty disclosures.
"""

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from backend.app.enterprise.audit_service import audit_service
from backend.app.intelligence.service import intel_service
from backend.db.models import (
    AnomalyRecord,
    AttackForecastRecord,
    HuntRecord,
    InvestigationRecord,
    SecurityIncident,
)

# Evidence-grounded MITRE ATT&CK transition priors (never claimed as confirmed events)
_TRANSITION_GRAPH: Dict[str, List[Dict[str, Any]]] = {
    "T1190": [
        {
            "technique": "T1059",
            "tactic": "Execution",
            "base_conf": 0.62,
            "rationale": "Public-facing exploit frequently precedes command/scripting execution.",
        },
        {
            "technique": "T1078",
            "tactic": "Privilege Escalation",
            "base_conf": 0.48,
            "rationale": "Compromised app context may harvest valid credentials.",
        },
    ],
    "T1110": [
        {
            "technique": "T1078",
            "tactic": "Initial Access",
            "base_conf": 0.68,
            "rationale": "Sustained brute-force attempts aim to obtain valid account access.",
        },
        {
            "technique": "T1021",
            "tactic": "Lateral Movement",
            "base_conf": 0.45,
            "rationale": "Valid credentials enable remote service pivoting.",
        },
    ],
    "T1078": [
        {
            "technique": "T1021",
            "tactic": "Lateral Movement",
            "base_conf": 0.64,
            "rationale": "Valid account misuse commonly transitions to lateral remote services.",
        },
        {
            "technique": "T1048",
            "tactic": "Exfiltration",
            "base_conf": 0.42,
            "rationale": "Authorized-looking sessions may exfiltrate over alternative channels.",
        },
    ],
    "T1059": [
        {
            "technique": "T1021",
            "tactic": "Lateral Movement",
            "base_conf": 0.58,
            "rationale": "Execution payloads commonly probe internal services.",
        },
        {
            "technique": "T1048",
            "tactic": "Exfiltration",
            "base_conf": 0.50,
            "rationale": "Scripted tooling can stage and exfiltrate sensitive data.",
        },
    ],
    "T1499": [
        {
            "technique": "T1190",
            "tactic": "Initial Access",
            "base_conf": 0.44,
            "rationale": "Endpoint DoS surges can mask concurrent application exploit attempts.",
        },
    ],
    "T1611": [
        {
            "technique": "T1021",
            "tactic": "Lateral Movement",
            "base_conf": 0.66,
            "rationale": "Container escape enables lateral movement across host/cluster services.",
        },
    ],
}


class AttackProgressionForecaster:
    """Generates bounded, tenant-scoped, explainable attack progression forecasts."""

    def generate_forecasts(
        self,
        db: Session,
        tenant_id: str,
        actor_username: str,
        incident_id: Optional[str] = None,
        investigation_id: Optional[str] = None,
        horizon_hours: int = 24,
    ) -> List[Dict[str, Any]]:
        scope = (tenant_id or "default").strip()
        inc: Optional[SecurityIncident] = None
        if incident_id:
            inc = db.query(SecurityIncident).filter_by(incident_id=uuid.UUID(incident_id)).first()
            if not inc:
                raise KeyError(f"Incident {incident_id} not found")
            if scope != "default" and not (inc.correlation_key or "").startswith(f"{scope}:"):
                raise PermissionError("Cross-tenant incident access denied")

        inv: Optional[InvestigationRecord] = None
        if investigation_id:
            inv = db.query(InvestigationRecord).filter_by(investigation_id=uuid.UUID(investigation_id)).first()
            if not inv:
                raise KeyError(f"Investigation {investigation_id} not found")
            if scope != "default" and (inv.scope_id or "default") != scope:
                raise PermissionError("Cross-tenant investigation access denied")
            if not inc and inv.incident_id:
                inc = db.query(SecurityIncident).filter_by(incident_id=inv.incident_id).first()

        # Gather tenant-scoped supporting evidence
        evidence: List[Dict[str, Any]] = []
        missing: List[str] = []

        if inc:
            evidence.append(
                {
                    "ref": f"incident:{inc.incident_id}",
                    "epistemic_status": "CONFIRMED",
                    "summary": f"{inc.technique_id} ({inc.severity}) on {inc.target_service} from {inc.source_id}",
                }
            )
            try:
                intel = intel_service.lookup(inc.source_id, "ip", scope=scope)
                evidence.append(
                    {
                        "ref": f"intel:{intel.indicator}",
                        "epistemic_status": "INFERRED",
                        "summary": f"Reputation={intel.reputation} (conf={intel.confidence:.2f}, source={intel.source})",
                    }
                )
            except ValueError:
                missing.append("No valid IP indicator for threat intelligence lookup")
        else:
            missing.append("No linked AEGIS incident; confidence bounded by sparse baseline evidence")

        anoms_q = db.query(AnomalyRecord)
        if scope != "default":
            anoms_q = anoms_q.filter(AnomalyRecord.scope_id == scope)
        anoms = anoms_q.order_by(AnomalyRecord.detected_at.desc()).limit(5).all()
        for a in anoms:
            evidence.append(
                {
                    "ref": f"anomaly:{a.anomaly_id}",
                    "epistemic_status": "CONFIRMED",
                    "summary": f"{a.entity}.{a.metric_name} deviation z={float(a.deviation_score):.2f}",
                }
            )
        if not anoms:
            missing.append("No recent behavioral anomaly records in tenant scope")

        hunts_q = db.query(HuntRecord)
        if scope != "default":
            hunts_q = hunts_q.filter(HuntRecord.scope_id == scope)
        hunts = hunts_q.order_by(HuntRecord.created_at.desc()).limit(3).all()
        for h in hunts:
            if h.match_count > 0:
                evidence.append(
                    {
                        "ref": f"hunt:{h.hunt_id}",
                        "epistemic_status": "INFERRED",
                        "summary": f"Hunt {h.hunt_type} matched {h.match_count} indicators",
                    }
                )

        base_tech = (inc.technique_id if inc else "T1190").upper()
        candidates = _TRANSITION_GRAPH.get(
            base_tech,
            [
                {
                    "technique": "T1021",
                    "tactic": "Lateral Movement",
                    "base_conf": 0.35,
                    "rationale": "Generic lateral-pivot prior due to unseen technique.",
                }
            ],
        )

        # Calibrate confidence strictly from available evidence density (never > 0.90)
        evidence_boost = min(0.18, 0.04 * len(evidence))
        if len(evidence) <= 1:
            uncertainty_note = (
                "LIMITED_EVIDENCE: Only sparse evidence available; forecast reflects low-confidence prior."
            )
        else:
            uncertainty_note = (
                f"PREDICTED progression only (not confirmed); calibrated from {len(evidence)} evidence items"
                + (f" with {len(missing)} missing signals." if missing else ".")
            )

        now = datetime.now(timezone.utc)
        expires = now + timedelta(hours=max(1, min(168, int(horizon_hours))))
        created: List[Dict[str, Any]] = []

        for cand in candidates:
            conf = round(
                min(0.90, max(0.15, float(cand["base_conf"]) + evidence_boost - (0.10 if len(evidence) <= 1 else 0.0))),
                4,
            )
            rec = AttackForecastRecord(
                forecast_id=uuid.uuid4(),
                tenant_id=scope,
                incident_id=inc.incident_id if inc else None,
                investigation_id=inv.investigation_id if inv else None,
                predicted_technique=cand["technique"],
                predicted_tactic=cand["tactic"],
                supporting_evidence=evidence,
                missing_evidence=missing,
                confidence=conf,
                horizon_hours=max(1, min(168, int(horizon_hours))),
                provenance="mitre_chain_markov_v1",
                epistemic_label="PREDICTED",
                uncertainty_note=uncertainty_note,
                explanation=cand["rationale"],
                status="ACTIVE",
                expires_at=expires,
                created_at=now,
            )
            db.add(rec)
            db.flush()
            created.append(self._serialize(rec, now))

        db.commit()
        audit_service.record_event(
            db,
            tenant_id=scope,
            actor_username=actor_username,
            action="ATTACK_FORECAST_GENERATED",
            resource_type="attack_forecast",
            resource_id=created[0]["forecast_id"] if created else "none",
            after_state={"count": len(created), "base_technique": base_tech},
        )
        return created

    def list_forecasts(self, db: Session, tenant_id: str, limit: int = 50) -> List[Dict[str, Any]]:
        scope = (tenant_id or "default").strip()
        q = db.query(AttackForecastRecord)
        if scope != "default":
            q = q.filter(AttackForecastRecord.tenant_id == scope)
        rows = q.order_by(AttackForecastRecord.created_at.desc()).limit(max(1, min(100, limit))).all()
        now = datetime.now(timezone.utc)
        return [self._serialize(r, now) for r in rows]

    @staticmethod
    def _serialize(r: AttackForecastRecord, now: datetime) -> Dict[str, Any]:
        exp = r.expires_at if r.expires_at.tzinfo else r.expires_at.replace(tzinfo=timezone.utc)
        status = "EXPIRED" if now > exp and r.status == "ACTIVE" else r.status
        return {
            "forecast_id": str(r.forecast_id),
            "tenant_id": r.tenant_id,
            "incident_id": str(r.incident_id) if r.incident_id else None,
            "investigation_id": str(r.investigation_id) if r.investigation_id else None,
            "predicted_technique": r.predicted_technique,
            "predicted_tactic": r.predicted_tactic,
            "supporting_evidence": r.supporting_evidence,
            "missing_evidence": r.missing_evidence,
            "confidence": float(r.confidence),
            "horizon_hours": r.horizon_hours,
            "provenance": r.provenance,
            "epistemic_label": r.epistemic_label,
            "uncertainty_note": r.uncertainty_note,
            "explanation": r.explanation,
            "status": status,
            "expires_at": exp.isoformat(),
            "created_at": r.created_at.isoformat(),
        }


attack_forecaster = AttackProgressionForecaster()
