"""
FastAPI Routes for Sprint 15 Production Operations, Prometheus /metrics,
Alertmanager Webhook Receiver, and Operational Incident Response (/api/v1/ops/*).
"""

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.app.auth.security import AuthenticatedUser, require_permission
from backend.app.distributed.jobs import distributed_job_service
from backend.app.distributed.outbox import outbox_service
from backend.app.distributed.redis_client import redis_coordinator
from backend.app.enterprise.audit_service import audit_service
from backend.app.ops.backup_scheduler import backup_scheduler
from backend.app.telemetry.redis_broker import broker
from backend.db.postgres import get_db, get_pool_stats

router = APIRouter(tags=["Production Operations & Monitoring"])

# Bounded in-memory operational alert/incident store (supplemented by durable EnterpriseAuditEvent)
_OPS_INCIDENTS: Dict[str, Dict[str, Any]] = {}


class OpsIncidentCreate(BaseModel):
    title: str = Field(..., min_length=3, max_length=200)
    severity: str = Field("HIGH", pattern="^(CRITICAL|HIGH|MEDIUM|LOW)$")
    runbook_ref: str = Field(..., min_length=3, max_length=128)
    evidence_refs: List[str] = Field(default_factory=list)


@router.get("/metrics", response_class=PlainTextResponse)
def prometheus_metrics(db: Session = Depends(get_db)) -> str:
    """Prometheus text exposition metrics for API, DB, Redis, Jobs, Outbox, WS, AI, and Backups."""
    from backend.app.ai_security.service import ai_security_service
    from backend.app.main import _latencies_ms, _obs_counts

    db_up = 0
    try:
        db.execute(text("SELECT 1"))
        db_up = 1
    except Exception:
        db_up = 0

    pool = get_pool_stats()
    qstats = pool.get("query_stats") or {}
    redis_h = redis_coordinator.health_check()
    broker_st = broker.get_status()
    jobs_st = distributed_job_service.get_queue_stats(db) if db_up else {}
    outbox_st = outbox_service.get_backlog_stats(db) if db_up else {}
    bkp_st = backup_scheduler.get_metrics()
    ai_h = ai_security_service.provider.health_check()

    lats = sorted(_latencies_ms)
    p95 = lats[int(0.95 * len(lats)) - 1] if lats else 0.0
    lines = [
        "# HELP bastionx_up API process liveness",
        "# TYPE bastionx_up gauge",
        "bastionx_up 1",
        f"bastionx_http_requests_total {_obs_counts.get('requests_total', 0)}",
        f"bastionx_http_errors_4xx_total {_obs_counts.get('errors_4xx', 0)}",
        f"bastionx_http_errors_5xx_total {_obs_counts.get('errors_5xx', 0)}",
        f"bastionx_http_latency_p95_ms {p95:.2f}",
        f"bastionx_db_up {db_up}",
        f"bastionx_db_pool_checkedout {int(pool.get('checkedout') or 0)}",
        f"bastionx_db_slow_queries_total {int(qstats.get('slow_queries') or 0)}",
        f"bastionx_redis_up {1 if redis_h.get('connected') else 0}",
        f"bastionx_redis_latency_ms {float(redis_h.get('latency_ms') or 0.0):.2f}",
        f"bastionx_jobs_pending {int(jobs_st.get('pending', 0))}",
        f"bastionx_jobs_dead_letter {int(jobs_st.get('dead_letter', 0))}",
        f"bastionx_outbox_backlog {int(outbox_st.get('pending', 0)) + int(outbox_st.get('failed', 0))}",
        f"bastionx_ws_active_connections {int(broker_st.get('active_subscribers', 0))}",
        f"bastionx_ws_malformed_events_total {int(broker_st.get('malformed_events', 0))}",
        f"bastionx_ai_circuit_open {1 if str(ai_h.operating_state.value).upper() == 'CIRCUIT_OPEN' else 0}",
        f"bastionx_backup_consecutive_failures {int(bkp_st.get('consecutive_failures', 0))}",
        f"bastionx_backup_last_age_seconds {float(bkp_st.get('last_backup_age_seconds') or 0.0):.2f}",
    ]
    return "\n".join(lines) + "\n"


@router.post("/api/v1/ops/alerts/webhook")
def receive_alertmanager_webhook(
    payload: Dict[str, Any],
    request: Request,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Alertmanager webhook receiver recording firing/resolved alerts into operational incidents."""
    corr_id = getattr(request.state, "correlation_id", str(uuid.uuid4()))
    raw_alerts = payload.get("alerts")
    alerts = raw_alerts if isinstance(raw_alerts, list) else []
    recorded = 0
    for al in alerts[:20]:
        if not isinstance(al, dict):
            continue
        labels = al.get("labels") or {}
        name = str(labels.get("alertname") or "UnknownAlert")[:128]
        sev = str(labels.get("severity") or "MEDIUM").upper()
        status = str(al.get("status") or "firing").lower()
        key = f"alert:{name}"
        if status == "resolved" and key in _OPS_INCIDENTS:
            _OPS_INCIDENTS[key]["status"] = "RESOLVED"
            _OPS_INCIDENTS[key]["resolved_at"] = datetime.now(timezone.utc).isoformat()
        else:
            if len(_OPS_INCIDENTS) >= 200:
                oldest = next(iter(_OPS_INCIDENTS))
                _OPS_INCIDENTS.pop(oldest, None)
            _OPS_INCIDENTS[key] = {
                "incident_id": key,
                "title": name,
                "severity": sev,
                "status": "OPEN",
                "correlation_id": corr_id,
                "runbook_ref": "system-docs/16-continuous-security-operations/INCIDENT_RESPONSE_RUNBOOKS.md",
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
        audit_service.record_event(
            db,
            tenant_id="default",
            actor_username="alertmanager",
            action=f"OPS_ALERT_{status.upper()}",
            resource_type="ops_alert",
            resource_id=name,
            correlation_id=corr_id,
            after_state={"severity": sev, "status": status},
        )
        recorded += 1
    return {"received": recorded, "open_incidents": sum(1 for v in _OPS_INCIDENTS.values() if v["status"] == "OPEN")}


@router.post("/api/v1/ops/incidents")
def create_ops_incident(
    req: OpsIncidentCreate,
    request: Request,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("organization:manage")),
) -> Dict[str, Any]:
    corr_id = getattr(request.state, "correlation_id", str(uuid.uuid4()))
    inc_id = f"ops-{uuid.uuid4().hex[:8]}"
    rec = {
        "incident_id": inc_id,
        "title": req.title,
        "severity": req.severity,
        "status": "OPEN",
        "owner": user.username,
        "correlation_id": corr_id,
        "runbook_ref": req.runbook_ref,
        "evidence_refs": req.evidence_refs,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    if len(_OPS_INCIDENTS) >= 200:
        _OPS_INCIDENTS.pop(next(iter(_OPS_INCIDENTS)), None)
    _OPS_INCIDENTS[inc_id] = rec
    audit_service.record_event(
        db,
        tenant_id=user.tenant_id,
        actor_username=user.username,
        action="OPS_INCIDENT_CREATED",
        resource_type="ops_incident",
        resource_id=inc_id,
        correlation_id=corr_id,
        after_state={"severity": req.severity, "runbook_ref": req.runbook_ref},
    )
    return rec


@router.get("/api/v1/ops/incidents")
def list_ops_incidents(
    limit: int = Query(50, ge=1, le=200),
    _: AuthenticatedUser = Depends(require_permission("incidents:view")),
) -> List[Dict[str, Any]]:
    return list(_OPS_INCIDENTS.values())[-limit:]


@router.post("/api/v1/ops/incidents/{incident_id}/resolve")
def resolve_ops_incident(
    incident_id: str,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("organization:manage")),
) -> Dict[str, Any]:
    rec = _OPS_INCIDENTS.get(incident_id)
    if not rec:
        raise HTTPException(status_code=404, detail="Operational incident not found")
    rec["status"] = "RESOLVED"
    rec["resolved_by"] = user.username
    rec["resolved_at"] = datetime.now(timezone.utc).isoformat()
    audit_service.record_event(
        db,
        tenant_id=user.tenant_id,
        actor_username=user.username,
        action="OPS_INCIDENT_RESOLVED",
        resource_type="ops_incident",
        resource_id=incident_id,
    )
    return rec


@router.get("/api/v1/ops/backups/status")
def get_backup_status(
    _: AuthenticatedUser = Depends(require_permission("incidents:view")),
) -> Dict[str, Any]:
    return backup_scheduler.get_metrics()
