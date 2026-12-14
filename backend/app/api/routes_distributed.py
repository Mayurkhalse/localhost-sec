"""
FastAPI Routes for Sprint 12 Distributed Jobs, Outbox Dispatch, Event Replay,
and Multi-Instance Observability (/api/v1/distributed/*).
"""

import os
import socket
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.auth.security import AuthenticatedUser, require_permission
from backend.app.distributed.jobs import distributed_job_service
from backend.app.distributed.outbox import outbox_service
from backend.app.distributed.redis_client import redis_coordinator
from backend.app.telemetry.redis_broker import broker
from backend.db.postgres import get_db, get_pool_stats

router = APIRouter(prefix="/api/v1/distributed", tags=["Distributed Scale & Observability"])


def get_instance_id() -> str:
    return os.getenv("BASTIONX_INSTANCE_ID") or f"{socket.gethostname()}-{os.getpid()}"


class EnqueueJobRequest(BaseModel):
    job_type: str = Field(..., min_length=2, max_length=64)
    idempotency_key: str = Field(..., min_length=2, max_length=128)
    payload: Dict[str, Any] = Field(default_factory=dict)
    max_attempts: int = Field(3, ge=1, le=10)


@router.post("/jobs")
def enqueue_distributed_job(
    req: EnqueueJobRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("investigations:create")),
) -> Dict[str, Any]:
    corr_id = getattr(request.state, "correlation_id", "api")
    try:
        return distributed_job_service.enqueue_job(
            db=db,
            tenant_id=user.tenant_id,
            job_type=req.job_type,
            idempotency_key=req.idempotency_key,
            correlation_id=corr_id,
            actor_username=user.username,
            payload=req.payload,
            max_attempts=req.max_attempts,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/jobs")
def list_distributed_jobs(
    limit: int = Query(25, ge=1, le=100),
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("incidents:view")),
) -> List[Dict[str, Any]]:
    return distributed_job_service.list_jobs(db, tenant_id=user.tenant_id, limit=limit)


@router.post("/jobs/{job_id}/cancel")
def cancel_distributed_job(
    job_id: str,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("investigations:create")),
) -> Dict[str, Any]:
    try:
        return distributed_job_service.cancel_job(db, tenant_id=user.tenant_id, job_id=job_id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/outbox/dispatch")
def dispatch_outbox_events(
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    _: AuthenticatedUser = Depends(require_permission("organization:manage")),
) -> Dict[str, Any]:
    return outbox_service.dispatch_pending(db, limit=limit)


@router.get("/events/replay")
def replay_tenant_events(
    since: Optional[str] = Query(None, max_length=64),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("telemetry:view")),
) -> List[Dict[str, Any]]:
    return outbox_service.list_events_since(db, tenant_id=user.tenant_id, since_iso=since, limit=limit)


@router.get("/metrics")
def distributed_observability_metrics(
    db: Session = Depends(get_db),
    _: AuthenticatedUser = Depends(require_permission("incidents:view")),
) -> Dict[str, Any]:
    return {
        "instance_id": get_instance_id(),
        "redis": redis_coordinator.health_check(),
        "websocket_broker": broker.get_status(),
        "postgres_pool": get_pool_stats(),
        "job_queue": distributed_job_service.get_queue_stats(db),
        "outbox_backlog": outbox_service.get_backlog_stats(db),
    }
