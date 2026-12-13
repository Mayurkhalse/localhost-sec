"""
FastAPI Routes for Threat Hunting, Attack Graph Intelligence, and Cross-Domain Investigations.
All endpoints enforce server-side JWT authentication, RBAC, bounded queries, and scope isolation.
"""

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.auth.security import AuthenticatedUser, require_permission
from backend.app.threat_hunting.attack_graph import AttackGraphQuery, attack_graph_service
from backend.app.threat_hunting.engine import threat_hunting_engine
from backend.app.threat_hunting.investigation_service import investigation_service
from backend.db.postgres import get_db

router_hunting = APIRouter(prefix="/api/v1/hunting", tags=["Threat Hunting"])
router_attack_graph = APIRouter(prefix="/api/v1/attack-graph", tags=["Attack Graph Intelligence"])
router_investigations = APIRouter(prefix="/api/v1/investigations", tags=["Cross-Domain Investigations"])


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
    try:
        res = threat_hunting_engine.create_hunt(
            db=db,
            hunt_type=req.hunt_type,
            query_spec=req.query_spec,
            initiated_by=user.username,
            scope_id=req.scope_id,
            lookback_hours=req.lookback_hours,
            limit=req.limit,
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
    _: AuthenticatedUser = Depends(require_permission("incidents:view")),
) -> List[Dict[str, Any]]:
    return [
        h.model_dump()
        for h in threat_hunting_engine.history_service.list_hunts(db, scope_id=scope_id, limit=limit, offset=offset)
    ]


@router_hunting.get("/hunts/{hunt_id}")
def get_hunt_details(
    hunt_id: str,
    scope_id: Optional[str] = Query(None, max_length=128),
    db: Session = Depends(get_db),
    _: AuthenticatedUser = Depends(require_permission("incidents:view")),
) -> Dict[str, Any]:
    try:
        res = threat_hunting_engine.history_service.get_hunt(db, hunt_id, scope_id=scope_id)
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
    _: AuthenticatedUser = Depends(require_permission("defense:propose")),
) -> Dict[str, Any]:
    try:
        return threat_hunting_engine.execute_hunt(db, hunt_id, scope_id=scope_id, limit=limit).model_dump()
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
    _: AuthenticatedUser = Depends(require_permission("incidents:view")),
) -> Dict[str, Any]:
    try:
        return attack_graph_service.build_graph(
            db,
            AttackGraphQuery(
                scope_id=req.scope_id,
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
    try:
        return investigation_service.run_investigation(
            db=db,
            title=req.title,
            target_entity=req.target_entity,
            initiated_by=user.username,
            incident_id=req.incident_id,
            scope_id=req.scope_id,
            include_ai=req.include_ai,
        ).model_dump()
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
    _: AuthenticatedUser = Depends(require_permission("incidents:view")),
) -> List[Dict[str, Any]]:
    return investigation_service.list_investigations(db, scope_id=scope_id, limit=limit, offset=offset)


@router_investigations.get("/{investigation_id}")
def get_investigation(
    investigation_id: str,
    scope_id: Optional[str] = Query(None, max_length=128),
    db: Session = Depends(get_db),
    _: AuthenticatedUser = Depends(require_permission("incidents:view")),
) -> Dict[str, Any]:
    try:
        return investigation_service.get_investigation(db, investigation_id, scope_id=scope_id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
