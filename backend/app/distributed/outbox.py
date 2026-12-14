"""
Transactional Outbox Service (Sprint 12).
Ensures security-critical events are committed atomically in PostgreSQL alongside
business data, dispatched asynchronously to Redis/WebSockets with retries, and
replayable per-tenant for WebSocket resynchronization.
"""

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from backend.app.telemetry.redis_broker import broker
from backend.db.models import TransactionalOutboxRecord


class TransactionalOutboxService:
    """PostgreSQL transactional outbox with idempotent dispatch and tenant-scoped replay."""

    def enqueue_event(
        self,
        db: Session,
        tenant_id: str,
        event_type: str,
        resource_type: str,
        resource_id: str,
        correlation_id: str,
        payload: Dict[str, Any],
        commit: bool = False,
    ) -> TransactionalOutboxRecord:
        now = datetime.now(timezone.utc)
        rec = TransactionalOutboxRecord(
            event_id=uuid.uuid4(),
            tenant_id=(tenant_id or "default").strip(),
            event_type=event_type.strip()[:128],
            resource_type=resource_type.strip()[:64],
            resource_id=str(resource_id)[:128],
            correlation_id=(correlation_id or "system")[:128],
            schema_version="1.0",
            payload=payload or {},
            status="PENDING",
            attempts=0,
            next_attempt_at=now,
            created_at=now,
        )
        db.add(rec)
        if commit:
            db.commit()
            db.refresh(rec)
        return rec

    @staticmethod
    def to_envelope(rec: TransactionalOutboxRecord) -> Dict[str, Any]:
        return {
            "event_id": str(rec.event_id),
            "event_type": rec.event_type,
            "tenant_id": rec.tenant_id,
            "correlation_id": rec.correlation_id,
            "timestamp": (
                rec.created_at if rec.created_at.tzinfo else rec.created_at.replace(tzinfo=timezone.utc)
            ).isoformat(),
            "schema_version": rec.schema_version,
            "resource_type": rec.resource_type,
            "resource_id": rec.resource_id,
            "payload": rec.payload,
        }

    def dispatch_pending(self, db: Session, limit: int = 50) -> Dict[str, Any]:
        now = datetime.now(timezone.utc)
        q = (
            db.query(TransactionalOutboxRecord)
            .filter(
                TransactionalOutboxRecord.status.in_(("PENDING", "FAILED")),
                TransactionalOutboxRecord.next_attempt_at <= now,
            )
            .order_by(TransactionalOutboxRecord.created_at.asc())
            .limit(max(1, min(200, limit)))
        )
        if db.bind and db.bind.dialect.name == "postgresql":
            q = q.with_for_update(skip_locked=True)
        rows = q.all()

        dispatched = 0
        failed = 0
        for rec in rows:
            envelope = self.to_envelope(rec)
            channel = f"tenant.{rec.tenant_id}.events"
            try:
                ok = broker.publish_event(channel, envelope)
                if ok or not broker.is_connected:
                    # In degraded Redis mode, broker still fans out to local subscribers;
                    # if Redis is connected, publish_event succeeded over Redis Pub/Sub.
                    if broker.is_connected:
                        rec.status = "DISPATCHED"
                        rec.dispatched_at = datetime.now(timezone.utc)
                        dispatched += 1
                    else:
                        rec.attempts += 1
                        backoff = min(60, 2 ** min(rec.attempts, 5))
                        rec.status = "FAILED"
                        rec.next_attempt_at = now + timedelta(seconds=backoff)
                        failed += 1
                else:
                    rec.attempts += 1
                    backoff = min(60, 2 ** min(rec.attempts, 5))
                    rec.status = "FAILED"
                    rec.next_attempt_at = now + timedelta(seconds=backoff)
                    failed += 1
            except Exception:
                rec.attempts += 1
                backoff = min(60, 2 ** min(rec.attempts, 5))
                rec.status = "FAILED"
                rec.next_attempt_at = now + timedelta(seconds=backoff)
                failed += 1
        db.commit()
        return {"checked": len(rows), "dispatched": dispatched, "failed": failed}

    def list_events_since(
        self,
        db: Session,
        tenant_id: str,
        since_iso: Optional[str] = None,
        limit: int = 50,
    ) -> List[Dict[str, Any]]:
        scope = (tenant_id or "default").strip()
        q = db.query(TransactionalOutboxRecord).filter(TransactionalOutboxRecord.tenant_id == scope)
        if since_iso:
            try:
                dt = datetime.fromisoformat(since_iso.replace("Z", "+00:00"))
                q = q.filter(TransactionalOutboxRecord.created_at > dt)
            except ValueError:
                pass
        rows = q.order_by(TransactionalOutboxRecord.created_at.asc()).limit(max(1, min(200, limit))).all()
        return [self.to_envelope(r) for r in rows]

    def get_backlog_stats(self, db: Session) -> Dict[str, int]:
        pending = db.query(TransactionalOutboxRecord).filter(TransactionalOutboxRecord.status == "PENDING").count()
        failed = db.query(TransactionalOutboxRecord).filter(TransactionalOutboxRecord.status == "FAILED").count()
        dispatched = (
            db.query(TransactionalOutboxRecord).filter(TransactionalOutboxRecord.status == "DISPATCHED").count()
        )
        return {"pending": pending, "failed": failed, "dispatched": dispatched}

    def purge_dispatched(self, db: Session, older_than_days: int = 30) -> int:
        cutoff = datetime.now(timezone.utc) - timedelta(days=max(1, older_than_days))
        deleted = (
            db.query(TransactionalOutboxRecord)
            .filter(
                TransactionalOutboxRecord.status == "DISPATCHED",
                TransactionalOutboxRecord.dispatched_at <= cutoff,
            )
            .delete(synchronize_session=False)
        )
        db.commit()
        return int(deleted or 0)


outbox_service = TransactionalOutboxService()
