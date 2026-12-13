"""
Unified Platform Operations API (/api/v1/platform/*).
Provides cross-domain overview, Workflow A (Simulation -> AEGIS),
Workflow B (Cyber Range -> AEGIS -> AI), and paginated execution/audit views.
"""

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.auth.security import AuthenticatedUser, require_permission
from backend.app.platform.orchestrator import platform_orchestrator
from backend.db.postgres import get_db

router = APIRouter(prefix="/api/v1/platform", tags=["Unified Platform Operations"])


class CyberRangeTelemetryRequest(BaseModel):
    source_service: str = "edge_gateway"
    target_service: str = "app_api"
    event_type: str = "exploit_attempt"
    metrics: Dict[str, Any] = Field(default_factory=dict)
    run_ai: bool = False


@router.get("/overview")
def get_platform_overview(
    db: Session = Depends(get_db),
    _: AuthenticatedUser = Depends(require_permission("incidents:view")),
) -> Dict[str, Any]:
    return platform_orchestrator.get_overview(db)


@router.get("/ranges")
def list_platform_ranges(
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    _: AuthenticatedUser = Depends(require_permission("incidents:view")),
) -> List[Dict[str, Any]]:
    return platform_orchestrator.list_ranges(db, limit=limit, offset=offset)


@router.post("/simulations/{run_id}/sync-aegis")
def sync_simulation_to_aegis(
    run_id: str,
    db: Session = Depends(get_db),
    _: AuthenticatedUser = Depends(require_permission("defense:propose")),
) -> Dict[str, Any]:
    try:
        return platform_orchestrator.sync_simulation_to_aegis(db, run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"Invalid run_id: {exc}")
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/cyber-range/{range_id}/telemetry")
def ingest_cyber_range_telemetry(
    range_id: str,
    req: CyberRangeTelemetryRequest,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("defense:propose")),
) -> Dict[str, Any]:
    try:
        return platform_orchestrator.ingest_cyber_range_telemetry(
            db=db,
            range_id=range_id,
            source_service=req.source_service,
            target_service=req.target_service,
            event_type=req.event_type,
            metrics=req.metrics,
            run_ai=req.run_ai,
            requested_by_user_id=str(user.user_id),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"Invalid range_id: {exc}")
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/executions")
def list_platform_executions(
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0),
    state: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    _: AuthenticatedUser = Depends(require_permission("incidents:view")),
) -> List[Dict[str, Any]]:
    return platform_orchestrator.list_executions(db, limit=limit, offset=offset, state=state)


@router.get("/audit")
def list_platform_audit(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    _: AuthenticatedUser = Depends(require_permission("incidents:view")),
) -> List[Dict[str, Any]]:
    return platform_orchestrator.list_audit_logs(db, limit=limit, offset=offset)
