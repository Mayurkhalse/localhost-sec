"""
FastAPI Routes for Human Approval Workflow (/api/v1/approvals/*).
Derives actor identity strictly from authenticated security context (RBAC).
"""

import uuid
from typing import Any, Dict, List

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.aegis.defense_state_machine import defense_state_machine
from backend.app.auth.security import AuthenticatedUser, require_permission
from backend.db.models import ApprovalAuditLog
from backend.db.postgres import get_db

router = APIRouter(prefix="/api/v1/approvals", tags=["Human Approvals"])


class ApprovalDecisionRequest(BaseModel):
    reason: str = Field("", max_length=500)


@router.get("/pending")
def list_pending_approvals(
    db: Session = Depends(get_db),
    _: AuthenticatedUser = Depends(require_permission("incidents:view")),
) -> List[Dict[str, Any]]:
    return defense_state_machine.list_pending_approvals(db)


@router.get("/{approval_id}")
def get_approval(
    approval_id: str,
    db: Session = Depends(get_db),
    _: AuthenticatedUser = Depends(require_permission("incidents:view")),
) -> Dict[str, Any]:
    try:
        return defense_state_machine.get_approval(db, approval_id)
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/{approval_id}/approve")
def approve_action(
    approval_id: str,
    req: ApprovalDecisionRequest,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("approval:decide")),
) -> Dict[str, Any]:
    try:
        return defense_state_machine.decide_approval(
            db=db,
            approval_id=approval_id,
            approve=True,
            actor_user_id=user.user_id,
            actor_username=user.username,
            reason=req.reason,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.post("/{approval_id}/reject")
def reject_action(
    approval_id: str,
    req: ApprovalDecisionRequest,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("approval:decide")),
) -> Dict[str, Any]:
    try:
        return defense_state_machine.decide_approval(
            db=db,
            approval_id=approval_id,
            approve=False,
            actor_user_id=user.user_id,
            actor_username=user.username,
            reason=req.reason,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.get("/{approval_id}/audit")
def get_approval_audit(
    approval_id: str,
    db: Session = Depends(get_db),
    _: AuthenticatedUser = Depends(require_permission("incidents:view")),
) -> List[Dict[str, Any]]:
    try:
        app_uuid = uuid.UUID(approval_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"Invalid approval_id: {exc}")
    rows = (
        db.query(ApprovalAuditLog)
        .filter_by(approval_id=app_uuid)
        .order_by(ApprovalAuditLog.recorded_at.asc())
        .all()
    )
    return [
        {
            "audit_id": str(r.audit_id),
            "actor_username": r.actor_username,
            "from_status": r.from_status,
            "to_status": r.to_status,
            "reason": r.reason,
            "recorded_at": r.recorded_at.isoformat() if r.recorded_at else None,
        }
        for r in rows
    ]
