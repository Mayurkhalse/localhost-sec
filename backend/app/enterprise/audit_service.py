"""
Durable Enterprise Audit Service (Sprint 08 Phase 4).
Persists append-only governance and security audit events to PostgreSQL (`enterprise_audit_events`)
with secret redaction, tenant isolation, correlation IDs, and bounded pagination.
"""

import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from backend.db.models import EnterpriseAuditEvent, TransactionalOutboxRecord

_SENSITIVE_KEYS = {"password", "token", "secret", "api_key", "authorization", "x-goog-api-key"}


def _sanitize_meta(data: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if not isinstance(data, dict):
        return {}
    out: Dict[str, Any] = {}
    for k, v in list(data.items())[:32]:
        key_str = str(k)[:64]
        if any(s in key_str.lower() for s in _SENSITIVE_KEYS):
            out[key_str] = "[REDACTED]"
        elif isinstance(v, dict):
            out[key_str] = _sanitize_meta(v)
        else:
            out[key_str] = v
    return out


class EnterpriseAuditService:
    """Thread-safe, durable PostgreSQL audit logger."""

    def __init__(self) -> None:
        self._lock = threading.Lock()

    def record_event(
        self,
        db: Session,
        tenant_id: str,
        actor_username: str,
        action: str,
        resource_type: str,
        resource_id: str,
        actor_id: Optional[str] = None,
        correlation_id: Optional[str] = None,
        outcome: str = "SUCCESS",
        before_state: Optional[Dict[str, Any]] = None,
        after_state: Optional[Dict[str, Any]] = None,
        source: str = "api",
        commit: bool = True,
    ) -> str:
        ev_id = uuid.uuid4()
        row = EnterpriseAuditEvent(
            event_id=ev_id,
            tenant_id=(tenant_id or "default").strip()[:128],
            actor_id=actor_id,
            actor_username=(actor_username or "system").strip()[:128],
            action=action.strip()[:128],
            resource_type=resource_type.strip()[:64],
            resource_id=str(resource_id).strip()[:128],
            correlation_id=correlation_id,
            outcome=outcome.strip()[:32],
            before_state=_sanitize_meta(before_state),
            after_state=_sanitize_meta(after_state),
            source=source.strip()[:64],
            recorded_at=datetime.now(timezone.utc),
        )
        outbox_row = TransactionalOutboxRecord(
            event_id=uuid.uuid4(),
            tenant_id=row.tenant_id,
            event_type=f"audit.{row.action.lower()}",
            resource_type=row.resource_type,
            resource_id=row.resource_id,
            correlation_id=(correlation_id or str(ev_id))[:128],
            schema_version="1.0",
            payload={
                "audit_event_id": str(ev_id),
                "actor_username": row.actor_username,
                "action": row.action,
                "outcome": row.outcome,
            },
            status="PENDING",
            attempts=0,
            next_attempt_at=row.recorded_at,
            created_at=row.recorded_at,
        )
        with self._lock:
            db.add(row)
            db.add(outbox_row)
            if commit:
                db.commit()
            else:
                db.flush()
        return str(ev_id)

    def list_events(
        self,
        db: Session,
        tenant_id: str,
        action: Optional[str] = None,
        resource_type: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> List[Dict[str, Any]]:
        q = db.query(EnterpriseAuditEvent).filter(EnterpriseAuditEvent.tenant_id == (tenant_id or "default").strip())
        if action:
            q = q.filter(EnterpriseAuditEvent.action == action.strip())
        if resource_type:
            q = q.filter(EnterpriseAuditEvent.resource_type == resource_type.strip())
        rows = (
            q.order_by(EnterpriseAuditEvent.recorded_at.desc())
            .offset(max(0, offset))
            .limit(max(1, min(200, limit)))
            .all()
        )
        return [
            {
                "event_id": str(r.event_id),
                "tenant_id": r.tenant_id,
                "actor_id": r.actor_id,
                "actor_username": r.actor_username,
                "action": r.action,
                "resource_type": r.resource_type,
                "resource_id": r.resource_id,
                "correlation_id": r.correlation_id,
                "outcome": r.outcome,
                "before_state": dict(r.before_state or {}),
                "after_state": dict(r.after_state or {}),
                "source": r.source,
                "recorded_at": r.recorded_at.isoformat(),
            }
            for r in rows
        ]


audit_service = EnterpriseAuditService()
