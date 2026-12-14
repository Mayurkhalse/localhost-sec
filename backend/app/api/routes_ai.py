"""
FastAPI Routes for Domain C AI Security Reasoning (/api/v1/ai/*).
Protected by RBAC, bounded input sizes, and zero credential exposure.
"""

import uuid
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.ai_security.exceptions import EvidenceValidationError, ProviderUnavailableError
from backend.app.ai_security.service import ai_security_service
from backend.app.auth.security import AuthenticatedUser, require_permission
from backend.db.models import SecurityIncident
from backend.db.postgres import get_db

router = APIRouter(prefix="/api/v1/ai", tags=["Domain C AI Security Reasoning"])


def _assert_incident_tenant_access(db: Session, user: AuthenticatedUser, incident_id: str) -> None:
    if user.tenant_id == "default":
        return
    try:
        inc_uuid = uuid.UUID(incident_id)
    except ValueError:
        return
    inc = db.query(SecurityIncident).filter(SecurityIncident.incident_id == inc_uuid).first()
    if inc and not (inc.correlation_key or "").startswith(f"{user.tenant_id}:"):
        raise HTTPException(status_code=403, detail="Cross-tenant incident access denied")


class ReasonRequest(BaseModel):
    incident_id: str = Field(..., min_length=1, max_length=64)
    strict_evidence: bool = False


class SubmitRecommendationRequest(BaseModel):
    recommendation_id: str = Field(..., min_length=1, max_length=64)
    current_state: Dict[str, Any] = Field(default_factory=dict)


class FeedbackRequest(BaseModel):
    reasoning_id: str = Field(..., min_length=1, max_length=64)
    helpful: bool
    accurate: bool
    notes: Optional[str] = Field(default=None, max_length=1000)


@router.post("/reason")
def reason_about_incident(
    req: ReasonRequest,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("defense:propose")),
) -> Dict[str, Any]:
    _assert_incident_tenant_access(db, user, req.incident_id)
    try:
        res = ai_security_service.analyze_incident(
            db=db,
            incident_id=req.incident_id,
            requested_by_user_id=user.user_id,
            strict_evidence=req.strict_evidence,
        )
        return res.model_dump()
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except EvidenceValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except ProviderUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


@router.get("/reason/{reasoning_id}")
def get_reasoning_session(
    reasoning_id: str,
    db: Session = Depends(get_db),
    _: AuthenticatedUser = Depends(require_permission("incidents:view")),
) -> Dict[str, Any]:
    try:
        data = ai_security_service.get_reasoning(db, reasoning_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not data:
        raise HTTPException(status_code=404, detail=f"Reasoning session {reasoning_id} not found")
    return data


@router.get("/incidents/{incident_id}/analysis")
def get_incident_analysis_history(
    incident_id: str,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("incidents:view")),
) -> List[Dict[str, Any]]:
    _assert_incident_tenant_access(db, user, incident_id)
    try:
        return ai_security_service.get_incident_analyses(db, incident_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/incidents/{incident_id}/recommendations")
def submit_ai_recommendation(
    incident_id: str,
    req: SubmitRecommendationRequest,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("defense:propose")),
) -> Dict[str, Any]:
    _assert_incident_tenant_access(db, user, incident_id)
    try:
        res = ai_security_service.submit_recommendation(
            db=db,
            recommendation_id=req.recommendation_id,
            current_state=req.current_state,
        )
        return res.model_dump()
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/provider/health")
def get_provider_health(
    _: AuthenticatedUser = Depends(require_permission("telemetry:view")),
) -> Dict[str, Any]:
    return ai_security_service.get_provider_health().model_dump()


@router.get("/status")
def get_ai_status(
    _: AuthenticatedUser = Depends(require_permission("telemetry:view")),
) -> Dict[str, Any]:
    return ai_security_service.get_status()


@router.post("/feedback")
def submit_reasoning_feedback(
    req: FeedbackRequest,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("incidents:view")),
) -> Dict[str, Any]:
    try:
        return ai_security_service.submit_feedback(
            db=db,
            reasoning_id=req.reasoning_id,
            helpful=req.helpful,
            accurate=req.accurate,
            notes=req.notes,
            submitted_by_user_id=user.user_id,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
