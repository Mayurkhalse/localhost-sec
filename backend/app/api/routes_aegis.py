"""
FastAPI Routes for AEGIS Detection, Correlation, and Defense State Machine (/api/v1/aegis/*).
Protected by RBAC.
"""

import uuid
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.aegis.adaptive_defense import adaptive_defense_service
from backend.app.aegis.behavioral_detection import behavioral_engine
from backend.app.aegis.correlation_engine import IncidentStatus, correlation_engine
from backend.app.aegis.defense_state_machine import defense_state_machine
from backend.app.aegis.detection_engine import detection_engine
from backend.app.aegis.risk_scoring import risk_scorer
from backend.app.auth.security import AuthenticatedUser, require_permission
from backend.app.schemas.models import DefensiveActionProposal
from backend.db.models import InvestigationRecord, SecurityIncident, TechniqueDetection
from backend.db.postgres import get_db

router = APIRouter(prefix="/api/v1/aegis", tags=["AEGIS Detection & Defense"])


def _aegis_tenant_scope(user: AuthenticatedUser, requested_scope: Optional[str]) -> str:
    if user.tenant_id != "default":
        if requested_scope and requested_scope.strip() not in ("default", user.tenant_id):
            raise HTTPException(status_code=403, detail="Cross-tenant scope access denied")
        return user.tenant_id
    return requested_scope.strip() if requested_scope else "default"


class TelemetryIngestRequest(BaseModel):
    source_id: str
    source_service: str
    target_service: str
    event_type: str
    timestamp: Optional[str] = None
    run_id: Optional[str] = None
    metrics: Dict[str, Any] = Field(default_factory=dict)


class ProposeDefenseRequest(BaseModel):
    incident_id: Optional[str] = None
    range_id: Optional[str] = None
    action: List[int] = Field(..., min_length=8, max_length=8)
    current_state: Dict[str, Any] = Field(default_factory=dict)
    require_human_approval: Optional[bool] = None
    approval_ttl_seconds: int = Field(300, ge=1, le=86400)


@router.post("/telemetry")
def ingest_telemetry(
    req: TelemetryIngestRequest,
    db: Session = Depends(get_db),
    _: AuthenticatedUser = Depends(require_permission("defense:propose")),
) -> Dict[str, Any]:
    payload = req.model_dump(exclude_none=True)
    detections = detection_engine.ingest_and_detect(db, payload)
    incidents = correlation_engine.correlate(db, detections)
    return {
        "detections": [d.model_dump() for d in detections],
        "incidents": [i.model_dump() for i in incidents],
    }


@router.get("/detections")
def list_detections(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    _: AuthenticatedUser = Depends(require_permission("incidents:view")),
) -> List[Dict[str, Any]]:
    rows = (
        db.query(TechniqueDetection).order_by(TechniqueDetection.detected_at.desc()).offset(offset).limit(limit).all()
    )
    return [
        {
            "detection_id": str(r.detection_id),
            "technique_id": r.inferred_technique_id,
            "detector_id": r.detector_id,
            "confidence": float(r.confidence),
            "analyst_status": r.analyst_status,
            "detected_at": r.detected_at.isoformat() if r.detected_at else None,
        }
        for r in rows
    ]


class IncidentStatusRequest(BaseModel):
    status: str


@router.get("/incidents")
def list_incidents(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    _: AuthenticatedUser = Depends(require_permission("incidents:view")),
) -> List[Dict[str, Any]]:
    rows = db.query(SecurityIncident).order_by(SecurityIncident.updated_at.desc()).offset(offset).limit(limit).all()
    out = []
    for r in rows:
        risk = risk_scorer.score_incident(
            severity=r.severity,
            confidence=0.9,
            detection_count=r.detection_count,
            distinct_techniques=1,
            target_service=r.target_service,
        )
        out.append(
            {
                "incident_id": str(r.incident_id),
                "correlation_key": r.correlation_key,
                "source_id": r.source_id,
                "target_service": r.target_service,
                "technique_id": r.technique_id,
                "severity": r.severity,
                "status": r.status,
                "detection_count": r.detection_count,
                "summary": r.summary,
                "risk_score": risk.total_score,
                "priority_tier": risk.priority_tier,
                "risk_breakdown": risk.model_dump(),
            }
        )
    return out


@router.post("/incidents/{incident_id}/status")
def update_incident_status(
    incident_id: str,
    req: IncidentStatusRequest,
    db: Session = Depends(get_db),
    _: AuthenticatedUser = Depends(require_permission("defense:propose")),
) -> Dict[str, Any]:
    try:
        target = IncidentStatus(req.status.upper())
        return correlation_engine.transition_incident(db, incident_id, target).model_dump()
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/incidents/chain/{source_id}")
def get_attack_chain(
    source_id: str,
    scope_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    _: AuthenticatedUser = Depends(require_permission("incidents:view")),
) -> Dict[str, Any]:
    return correlation_engine.correlate_attack_chain(db, source_id, scope_id=scope_id)


@router.post("/defense/propose")
def propose_defense(
    req: ProposeDefenseRequest,
    db: Session = Depends(get_db),
    _: AuthenticatedUser = Depends(require_permission("defense:propose")),
) -> Dict[str, Any]:
    try:
        proposal = DefensiveActionProposal.from_list(req.action)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid action vector: {exc}")

    return defense_state_machine.propose_defense(
        db=db,
        proposed_action=proposal,
        incident_id=req.incident_id,
        range_id=req.range_id,
        current_state=req.current_state,
        require_human_approval=req.require_human_approval,
        approval_ttl_seconds=req.approval_ttl_seconds,
    )


class EvaluateAnomalyRequest(BaseModel):
    scope_id: str = Field("default", max_length=128)
    entity: str = Field(..., min_length=1, max_length=128)
    metric_name: str = Field(..., min_length=1, max_length=64)
    observed_value: Any
    event_id: Optional[str] = Field(default=None, max_length=128)


class AdaptiveRecommendRequest(BaseModel):
    incident_id: Optional[str] = Field(default=None, max_length=64)
    investigation_id: Optional[str] = Field(default=None, max_length=64)
    range_id: Optional[str] = Field(default=None, max_length=64)
    submit_for_approval: bool = True


@router.post("/anomalies/evaluate")
def evaluate_behavioral_anomaly(
    req: EvaluateAnomalyRequest,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("defense:propose")),
) -> Dict[str, Any]:
    eff_scope = _aegis_tenant_scope(user, req.scope_id)
    return behavioral_engine.evaluate_metric(
        db=db,
        scope_id=eff_scope,
        entity=req.entity,
        metric_name=req.metric_name,
        observed_value=req.observed_value,
        event_id=req.event_id,
    ).model_dump()


@router.get("/anomalies")
def list_behavioral_anomalies(
    scope_id: Optional[str] = Query(None, max_length=128),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("incidents:view")),
) -> List[Dict[str, Any]]:
    eff_scope = _aegis_tenant_scope(user, scope_id) if (scope_id or user.tenant_id != "default") else None
    return behavioral_engine.list_anomalies(db, scope_id=eff_scope, limit=limit, offset=offset)


@router.post("/adaptive-defense/recommend")
def recommend_adaptive_defense(
    req: AdaptiveRecommendRequest,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("defense:propose")),
) -> Dict[str, Any]:
    if req.investigation_id and user.tenant_id != "default":
        try:
            inv_row = db.query(InvestigationRecord).filter_by(investigation_id=uuid.UUID(req.investigation_id)).first()
            if inv_row and inv_row.scope_id and inv_row.scope_id != user.tenant_id:
                raise HTTPException(status_code=403, detail="Cross-tenant investigation recommendation denied")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=f"Invalid investigation_id: {exc}")
    try:
        return adaptive_defense_service.recommend_and_propose(
            db=db,
            incident_id=req.incident_id,
            investigation_id=req.investigation_id,
            range_id=req.range_id,
            submit_for_approval=req.submit_for_approval,
        ).model_dump()
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/adaptive-defense/recommendations")
def list_adaptive_defense_recommendations(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    _: AuthenticatedUser = Depends(require_permission("incidents:view")),
) -> List[Dict[str, Any]]:
    return adaptive_defense_service.list_recommendations(db, limit=limit, offset=offset)
