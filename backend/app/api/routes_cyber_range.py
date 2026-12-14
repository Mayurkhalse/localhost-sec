"""
FastAPI Routes for Per-Run Cyber-Range Orchestration (/api/v1/cyber-range/*).
Protected by RBAC (deny-by-default).
"""

import uuid
from typing import Any, Dict, List

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.auth.security import AuthenticatedUser, require_permission
from backend.app.cyber_range.orchestrator import cyber_range_orchestrator
from backend.db.models import CyberRange, Organization, OrganizationMembership
from backend.db.postgres import get_db

router = APIRouter(prefix="/api/v1/cyber-range", tags=["Cyber-Range Orchestration"])


def _assert_range_tenant_access(db: Session, user: AuthenticatedUser, range_id: str) -> None:
    if user.tenant_id == "default":
        return
    try:
        rid = uuid.UUID(range_id)
    except ValueError:
        return
    rng = db.query(CyberRange).filter_by(range_id=rid).first()
    if rng and rng.created_by is not None:
        org = db.query(Organization).filter_by(slug=user.tenant_id).first()
        if not org:
            raise HTTPException(status_code=403, detail="Cross-tenant cyber-range access denied")
        mem = (
            db.query(OrganizationMembership)
            .filter_by(org_id=org.org_id, user_id=rng.created_by, status="ACTIVE")
            .first()
        )
        if not mem:
            raise HTTPException(status_code=403, detail="Cross-tenant cyber-range access denied")


class CreateCyberRangeRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    scenario_name: str = Field("black_sky")
    auto_start: bool = Field(True)


@router.post("/create")
def create_cyber_range(
    req: CreateCyberRangeRequest,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("cyber_range:create")),
) -> Dict[str, Any]:
    return cyber_range_orchestrator.create_range(
        db=db,
        name=req.name,
        scenario_name=req.scenario_name,
        created_by_user_id=user.user_id,
        auto_start=req.auto_start,
    )


@router.get("/{range_id}")
def get_cyber_range(
    range_id: str,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("telemetry:view")),
) -> Dict[str, Any]:
    _assert_range_tenant_access(db, user, range_id)
    try:
        return cyber_range_orchestrator.get_range(db, range_id)
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/{range_id}/topology")
def get_cyber_range_topology(
    range_id: str,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("telemetry:view")),
) -> Dict[str, Any]:
    _assert_range_tenant_access(db, user, range_id)
    try:
        data = cyber_range_orchestrator.get_range(db, range_id)
        return {"range_id": range_id, "topology": data["topology"], "isolation_mode": data["isolation_mode"]}
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/{range_id}/containers")
def get_cyber_range_containers(
    range_id: str,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("telemetry:view")),
) -> List[Dict[str, Any]]:
    _assert_range_tenant_access(db, user, range_id)
    try:
        cyber_range_orchestrator.get_range(db, range_id)
        return cyber_range_orchestrator.get_containers(db, range_id)
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/{range_id}/start")
def start_cyber_range(
    range_id: str,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("cyber_range:control")),
) -> Dict[str, Any]:
    _assert_range_tenant_access(db, user, range_id)
    try:
        return cyber_range_orchestrator.start_range(db, range_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.post("/{range_id}/stop")
def stop_cyber_range(
    range_id: str,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("cyber_range:control")),
) -> Dict[str, Any]:
    _assert_range_tenant_access(db, user, range_id)
    try:
        return cyber_range_orchestrator.stop_range(db, range_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.delete("/{range_id}")
def delete_cyber_range(
    range_id: str,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("cyber_range:control")),
) -> Dict[str, Any]:
    _assert_range_tenant_access(db, user, range_id)
    try:
        return cyber_range_orchestrator.delete_range(db, range_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
