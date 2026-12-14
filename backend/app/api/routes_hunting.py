"""
FastAPI Routes for Threat Hunting, Attack Graph Intelligence, and Cross-Domain Investigations.
All endpoints enforce server-side JWT authentication, RBAC, bounded queries, and scope isolation.
"""

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.auth.security import AuthenticatedUser, require_permission
from backend.app.enterprise.audit_service import audit_service
from backend.app.threat_hunting.attack_graph import AttackGraphQuery, attack_graph_service
from backend.app.threat_hunting.engine import threat_hunting_engine
from backend.app.threat_hunting.investigation_service import investigation_service
from backend.db.models import (
    InvestigationAuditRecord,
    InvestigationCollaboration,
    InvestigationRecord,
    SecurityIncident,
)
from backend.db.postgres import get_db

router_hunting = APIRouter(prefix="/api/v1/hunting", tags=["Threat Hunting"])
router_attack_graph = APIRouter(prefix="/api/v1/attack-graph", tags=["Attack Graph Intelligence"])
router_investigations = APIRouter(prefix="/api/v1/investigations", tags=["Cross-Domain Investigations"])


def _resolve_tenant_scope(user: AuthenticatedUser, requested_scope: Optional[str]) -> Optional[str]:
    """Enforces server-side tenant identity: multi-tenant users cannot override their tenant_id."""
    if user.tenant_id != "default":
        if requested_scope and requested_scope.strip() != user.tenant_id:
            raise HTTPException(status_code=403, detail="Cross-tenant scope access denied")
        return user.tenant_id
    return requested_scope.strip() if requested_scope else None


class CreateHuntRequest(BaseModel):
    hunt_type: str = Field(..., min_length=2, max_length=32)
    query_spec: Dict[str, Any] = Field(default_factory=dict)
    scope_id: Optional[str] = Field(default=None, max_length=128)
    lookback_hours: int = Field(24, ge=1, le=720)
    limit: int = Field(50, ge=1, le=200)


class BuildGraphRequest(BaseModel):
    scope_id: str = Field("default", max_length=128)
    incident_id: Optional[str] = Field(default=None, max_length=64)
    source_id: Optional[str] = Field(default=None, max_length=128)
    max_depth: int = Field(3, ge=1, le=5)


class CreateInvestigationRequest(BaseModel):
    title: str = Field(..., min_length=3, max_length=255)
    target_entity: str = Field(..., min_length=1, max_length=128)
    incident_id: Optional[str] = Field(default=None, max_length=64)
    scope_id: Optional[str] = Field(default=None, max_length=128)
    include_ai: bool = True


@router_hunting.post("/hunts")
def create_hunt(
    req: CreateHuntRequest,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("defense:propose")),
) -> Dict[str, Any]:
    eff_scope = _resolve_tenant_scope(user, req.scope_id)
    try:
        res = threat_hunting_engine.create_hunt(
            db=db,
            hunt_type=req.hunt_type,
            query_spec=req.query_spec,
            initiated_by=user.username,
            scope_id=eff_scope,
            lookback_hours=req.lookback_hours,
            limit=req.limit,
        )
        audit_service.record_event(
            db,
            tenant_id=user.tenant_id,
            actor_id=user.user_id,
            actor_username=user.username,
            action="HUNT_CREATED",
            resource_type="hunt",
            resource_id=res.hunt_id,
            after_state={"hunt_type": res.hunt_type, "scope_id": eff_scope},
        )
        return res.model_dump()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router_hunting.get("/hunts")
def list_hunts(
    scope_id: Optional[str] = Query(None, max_length=128),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("incidents:view")),
) -> List[Dict[str, Any]]:
    eff_scope = _resolve_tenant_scope(user, scope_id)
    return [
        h.model_dump()
        for h in threat_hunting_engine.history_service.list_hunts(db, scope_id=eff_scope, limit=limit, offset=offset)
    ]


@router_hunting.get("/hunts/{hunt_id}")
def get_hunt_details(
    hunt_id: str,
    scope_id: Optional[str] = Query(None, max_length=128),
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("incidents:view")),
) -> Dict[str, Any]:
    eff_scope = _resolve_tenant_scope(user, scope_id)
    try:
        res = threat_hunting_engine.history_service.get_hunt(db, hunt_id, scope_id=eff_scope)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not res:
        raise HTTPException(status_code=404, detail=f"Hunt {hunt_id} not found")
    return res.model_dump()


@router_hunting.post("/hunts/{hunt_id}/execute")
def execute_hunt(
    hunt_id: str,
    scope_id: Optional[str] = Query(None, max_length=128),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("defense:propose")),
) -> Dict[str, Any]:
    eff_scope = _resolve_tenant_scope(user, scope_id)
    try:
        return threat_hunting_engine.execute_hunt(db, hunt_id, scope_id=eff_scope, limit=limit).model_dump()
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router_hunting.get("/rules")
def list_hunt_rules(
    _: AuthenticatedUser = Depends(require_permission("incidents:view")),
) -> List[Dict[str, Any]]:
    return [r.model_dump() for r in threat_hunting_engine._builtin_rules]


@router_hunting.get("/metrics")
def get_hunting_metrics(
    _: AuthenticatedUser = Depends(require_permission("incidents:view")),
) -> Dict[str, Any]:
    return threat_hunting_engine.get_metrics()


@router_attack_graph.post("/build")
def build_attack_graph(
    req: BuildGraphRequest,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("incidents:view")),
) -> Dict[str, Any]:
    eff_scope = _resolve_tenant_scope(user, req.scope_id if req.scope_id != "default" else None) or "default"
    if req.incident_id and user.tenant_id != "default":
        try:
            inc_uuid = uuid.UUID(req.incident_id)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid incident_id format")
        inc = db.query(SecurityIncident).filter(SecurityIncident.incident_id == inc_uuid).first()
        if inc and not (inc.correlation_key or "").startswith(f"{user.tenant_id}:"):
            raise HTTPException(status_code=403, detail="Cross-tenant incident access denied")
    try:
        return attack_graph_service.build_graph(
            db,
            AttackGraphQuery(
                scope_id=eff_scope,
                incident_id=req.incident_id,
                source_id=req.source_id,
                max_depth=req.max_depth,
            ),
        ).model_dump()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router_investigations.post("")
def create_and_run_investigation(
    req: CreateInvestigationRequest,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("defense:propose")),
) -> Dict[str, Any]:
    eff_scope = _resolve_tenant_scope(user, req.scope_id)
    try:
        rep = investigation_service.run_investigation(
            db=db,
            title=req.title,
            target_entity=req.target_entity,
            initiated_by=user.username,
            incident_id=req.incident_id,
            scope_id=eff_scope,
            include_ai=req.include_ai,
        )
        audit_service.record_event(
            db,
            tenant_id=user.tenant_id,
            actor_id=user.user_id,
            actor_username=user.username,
            action="INVESTIGATION_CREATED",
            resource_type="investigation",
            resource_id=rep.investigation_id,
            after_state={"title": rep.title, "scope_id": eff_scope},
        )
        return rep.model_dump()
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router_investigations.get("")
def list_investigations(
    scope_id: Optional[str] = Query(None, max_length=128),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("incidents:view")),
) -> List[Dict[str, Any]]:
    eff_scope = _resolve_tenant_scope(user, scope_id)
    return investigation_service.list_investigations(db, scope_id=eff_scope, limit=limit, offset=offset)


@router_investigations.get("/{investigation_id}")
def get_investigation(
    investigation_id: str,
    scope_id: Optional[str] = Query(None, max_length=128),
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("incidents:view")),
) -> Dict[str, Any]:
    eff_scope = _resolve_tenant_scope(user, scope_id)
    try:
        return investigation_service.get_investigation(db, investigation_id, scope_id=eff_scope)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


class InvestigationCollaborateRequest(BaseModel):
    owner_username: Optional[str] = Field(default=None, max_length=128)
    assigned_analysts: Optional[List[str]] = None
    priority: Optional[str] = Field(default=None, max_length=16)
    note: Optional[str] = Field(default=None, max_length=1000)
    status: Optional[str] = Field(default=None, max_length=32)
    resolution_note: Optional[str] = Field(default=None, max_length=1000)


@router_investigations.post("/{investigation_id}/collaborate")
def collaborate_on_investigation(
    investigation_id: str,
    req: InvestigationCollaborateRequest,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("investigations:assign")),
) -> Dict[str, Any]:
    try:
        inv_uuid = uuid.UUID(investigation_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"Invalid investigation_id: {exc}")

    inv = db.query(InvestigationRecord).filter_by(investigation_id=inv_uuid).first()
    if not inv:
        raise HTTPException(status_code=404, detail=f"Investigation {investigation_id} not found")
    if user.tenant_id != "default" and inv.scope_id != user.tenant_id:
        raise HTTPException(status_code=403, detail="Cross-tenant investigation modification denied")

    collab = db.query(InvestigationCollaboration).filter_by(investigation_id=inv_uuid).first()
    if not collab:
        collab = InvestigationCollaboration(
            collab_id=uuid.uuid4(),
            investigation_id=inv_uuid,
            tenant_id=inv.scope_id or user.tenant_id,
            owner_username=inv.initiated_by,
            assigned_analysts=[],
            priority="MEDIUM",
            internal_notes=[],
        )
        db.add(collab)
        db.flush()

    if req.owner_username:
        collab.owner_username = req.owner_username.strip()
    if req.assigned_analysts is not None:
        collab.assigned_analysts = [a.strip() for a in req.assigned_analysts[:10] if a.strip()]
    if req.priority:
        collab.priority = req.priority.strip().upper()
    if req.note:
        notes = list(collab.internal_notes or [])
        notes.append({"author": user.username, "note": req.note.strip(), "at": datetime.now(timezone.utc).isoformat()})
        collab.internal_notes = notes[-50:]
    if req.status:
        inv.status = req.status.strip().upper()
        if inv.status == "CLOSED":
            collab.closed_by = user.username
            collab.closed_at = datetime.now(timezone.utc)
            if req.resolution_note:
                collab.resolution_note = req.resolution_note.strip()
    collab.updated_at = datetime.now(timezone.utc)
    inv.updated_at = datetime.now(timezone.utc)

    db.add(
        InvestigationAuditRecord(
            audit_id=uuid.uuid4(),
            investigation_id=inv_uuid,
            actor=user.username,
            action="COLLABORATION_UPDATED",
            detail=f"status={inv.status}, owner={collab.owner_username}, priority={collab.priority}",
        )
    )
    db.commit()
    audit_service.record_event(
        db,
        tenant_id=user.tenant_id,
        actor_id=user.user_id,
        actor_username=user.username,
        action="INVESTIGATION_UPDATED",
        resource_type="investigation",
        resource_id=investigation_id,
        after_state={"status": inv.status, "owner": collab.owner_username, "assigned": collab.assigned_analysts},
    )
    return {
        "investigation_id": investigation_id,
        "tenant_id": collab.tenant_id,
        "status": inv.status,
        "owner_username": collab.owner_username,
        "assigned_analysts": collab.assigned_analysts,
        "priority": collab.priority,
        "internal_notes": collab.internal_notes,
        "closed_by": collab.closed_by,
        "resolution_note": collab.resolution_note,
    }
