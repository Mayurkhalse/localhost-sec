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
from backend.db.models import (
    ActionApproval,
    ApprovalAuditLog,
    CyberRange,
    Organization,
    OrganizationMembership,
    SecurityIncident,
)
from backend.db.postgres import get_db

router = APIRouter(prefix="/api/v1/approvals", tags=["Human Approvals"])


def _approval_belongs_to_tenant(db: Session, approval: ActionApproval, tenant_id: str) -> bool:
    if tenant_id == "default":
        return True
    if approval.incident_id is not None:
        inc = db.query(SecurityIncident).filter_by(incident_id=approval.incident_id).first()
        if inc and ":" in inc.correlation_key:
            prefix = inc.correlation_key.split(":", 1)[0]
            if prefix != tenant_id:
                return False
    if approval.range_id is not None:
        rng = db.query(CyberRange).filter_by(range_id=approval.range_id).first()
        if rng and rng.created_by_user_id is not None:
            org = db.query(Organization).filter_by(slug=tenant_id).first()
            if not org:
                return False
            mem = (
                db.query(OrganizationMembership)
                .filter_by(org_id=org.org_id, user_id=rng.created_by_user_id, status="ACTIVE")
                .first()
            )
            if not mem:
                return False
    return True


def _assert_approval_tenant_access(db: Session, user: AuthenticatedUser, approval_id: str) -> None:
    if user.tenant_id == "default":
        return
    try:
        app_uuid = uuid.UUID(approval_id)
    except ValueError:
        return
    approval = db.query(ActionApproval).filter_by(approval_id=app_uuid).first()
    if approval is not None and not _approval_belongs_to_tenant(db, approval, user.tenant_id):
        raise HTTPException(status_code=403, detail="Cross-tenant approval access denied")


class ApprovalDecisionRequest(BaseModel):
    reason: str = Field("", max_length=500)


@router.get("/pending")
def list_pending_approvals(
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("incidents:view")),
) -> List[Dict[str, Any]]:
    rows = defense_state_machine.list_pending_approvals(db)
    if user.tenant_id == "default":
        return rows
    out: List[Dict[str, Any]] = []
    for item in rows:
        app = db.query(ActionApproval).filter_by(approval_id=uuid.UUID(item["approval_id"])).first()
        if app and _approval_belongs_to_tenant(db, app, user.tenant_id):
            out.append(item)
    return out


@router.get("/{approval_id}")
def get_approval(
    approval_id: str,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("incidents:view")),
) -> Dict[str, Any]:
    _assert_approval_tenant_access(db, user, approval_id)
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
    _assert_approval_tenant_access(db, user, approval_id)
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
    _assert_approval_tenant_access(db, user, approval_id)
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
    user: AuthenticatedUser = Depends(require_permission("incidents:view")),
) -> List[Dict[str, Any]]:
    _assert_approval_tenant_access(db, user, approval_id)
    try:
        app_uuid = uuid.UUID(approval_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"Invalid approval_id: {exc}")
    rows = db.query(ApprovalAuditLog).filter_by(approval_id=app_uuid).order_by(ApprovalAuditLog.recorded_at.asc()).all()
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
