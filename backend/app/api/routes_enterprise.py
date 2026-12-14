"""
FastAPI Routes for Enterprise Multi-Tenant Organizations, Durable Audit Explorer,
and Scoped Data Retention (/api/v1/enterprise/*).
"""

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.auth.security import AuthenticatedUser, require_permission
from backend.app.enterprise.audit_service import audit_service
from backend.app.enterprise.org_service import org_service
from backend.app.enterprise.retention_service import retention_service
from backend.db.postgres import get_db

router = APIRouter(prefix="/api/v1/enterprise", tags=["Enterprise Multi-Tenant Governance"])


class CreateOrgRequest(BaseModel):
    slug: str = Field(..., min_length=3, max_length=64)
    name: str = Field(..., min_length=2, max_length=128)


class AddMemberRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=128)
    role_name: str = Field("VIEWER", max_length=64)


class SwitchOrgRequest(BaseModel):
    org_id: str = Field(..., min_length=2, max_length=128)


class RetentionPolicyRequest(BaseModel):
    resource_type: str = Field(..., min_length=3, max_length=64)
    retention_days: int = Field(90, ge=1, le=3650)
    legal_hold: bool = False
    enabled: bool = True


class ExecuteRetentionRequest(BaseModel):
    dry_run: bool = True
    batch_limit: int = Field(200, ge=1, le=500)


@router.post("/orgs")
def create_organization(
    req: CreateOrgRequest,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("organization:manage")),
) -> Dict[str, Any]:
    try:
        return org_service.create_organization(db, slug=req.slug, name=req.name, actor_username=user.username)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/orgs")
def list_organizations(
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("organization:view")),
) -> List[Dict[str, Any]]:
    return org_service.list_organizations(db, user_id=user.user_id, is_admin="ADMIN" in user.roles)


@router.post("/orgs/switch")
def switch_organization(
    req: SwitchOrgRequest,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("organization:view")),
) -> Dict[str, Any]:
    try:
        return org_service.switch_organization(
            db, user_id=user.user_id, username=user.username, org_identifier=req.org_id
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))


@router.post("/orgs/{org_slug}/members")
def add_organization_member(
    org_slug: str,
    req: AddMemberRequest,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("members:manage")),
) -> Dict[str, Any]:
    try:
        return org_service.add_or_update_member(
            db, org_identifier=org_slug, username=req.username, role_name=req.role_name, actor_username=user.username
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/orgs/{org_slug}/members")
def list_organization_members(
    org_slug: str,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("members:view")),
) -> List[Dict[str, Any]]:
    if user.tenant_id != "default" and user.tenant_id != org_slug.strip().lower() and "ADMIN" not in user.roles:
        raise HTTPException(status_code=403, detail="Cross-tenant member listing denied")
    try:
        return org_service.list_members(db, org_slug=org_slug)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/audit")
def list_enterprise_audit_events(
    action: Optional[str] = Query(None, max_length=128),
    resource_type: Optional[str] = Query(None, max_length=64),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("audit:view")),
) -> List[Dict[str, Any]]:
    return audit_service.list_events(
        db=db,
        tenant_id=user.tenant_id,
        action=action,
        resource_type=resource_type,
        limit=limit,
        offset=offset,
    )


@router.post("/retention/policies")
def upsert_retention_policy(
    req: RetentionPolicyRequest,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("retention:manage")),
) -> Dict[str, Any]:
    try:
        return retention_service.upsert_policy(
            db=db,
            tenant_id=user.tenant_id,
            resource_type=req.resource_type,
            retention_days=req.retention_days,
            legal_hold=req.legal_hold,
            enabled=req.enabled,
            actor_username=user.username,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/retention/policies")
def list_retention_policies(
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("audit:view")),
) -> List[Dict[str, Any]]:
    return retention_service.list_policies(db=db, tenant_id=user.tenant_id)


@router.post("/retention/execute")
def execute_retention(
    req: ExecuteRetentionRequest,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("retention:manage")),
) -> Dict[str, Any]:
    return retention_service.execute_retention(
        db=db,
        tenant_id=user.tenant_id,
        actor_username=user.username,
        dry_run=req.dry_run,
        batch_limit=req.batch_limit,
    )
