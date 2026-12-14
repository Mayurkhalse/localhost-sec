"""
Distributed Background Job System (Sprint 12).
Durable PostgreSQL-backed job queue with FOR UPDATE SKIP LOCKED claiming,
fencing tokens, bounded retries with exponential backoff, dead-letter handling,
lease recovery, and strict authorization revalidation before consequential execution.
"""

import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import or_
from sqlalchemy.orm import Session

from backend.app.distributed.outbox import outbox_service
from backend.db.models import BackgroundJobRecord, Organization, OrganizationMembership, User


class DistributedJobService:
    """Concurrency-safe distributed background job queue & processor."""

    def enqueue_job(
        self,
        db: Session,
        tenant_id: str,
        job_type: str,
        idempotency_key: str,
        correlation_id: str,
        actor_username: str,
        payload: Optional[Dict[str, Any]] = None,
        max_attempts: int = 3,
    ) -> Dict[str, Any]:
        scope = (tenant_id or "default").strip()
        idem = (idempotency_key or "").strip()[:128]
        if not idem:
            raise ValueError("idempotency_key is required")

        existing = db.query(BackgroundJobRecord).filter_by(tenant_id=scope, idempotency_key=idem).first()
        if existing:
            return self._serialize(existing)

        now = datetime.now(timezone.utc)
        rec = BackgroundJobRecord(
            job_id=uuid.uuid4(),
            tenant_id=scope,
            job_type=job_type.strip()[:64],
            idempotency_key=idem,
            correlation_id=(correlation_id or "system")[:128],
            actor_username=actor_username.strip()[:128],
            status="PENDING",
            payload=payload or {},
            attempts=0,
            max_attempts=max(1, min(10, int(max_attempts))),
            fencing_token=0,
            next_run_at=now,
            created_at=now,
            updated_at=now,
        )
        db.add(rec)
        outbox_service.enqueue_event(
            db,
            tenant_id=scope,
            event_type="job.enqueued",
            resource_type="distributed_job",
            resource_id=str(rec.job_id),
            correlation_id=rec.correlation_id,
            payload={"job_type": rec.job_type, "status": "PENDING"},
        )
        db.commit()
        db.refresh(rec)
        return self._serialize(rec)

    def claim_next_job(
        self, db: Session, worker_id: str, lease_seconds: int = 60, tenant_id: Optional[str] = None
    ) -> Optional[Dict[str, Any]]:
        now = datetime.now(timezone.utc)
        lease_exp = now + timedelta(seconds=max(5, min(600, lease_seconds)))
        q = db.query(BackgroundJobRecord).filter(
            or_(
                BackgroundJobRecord.status == "PENDING",
                (BackgroundJobRecord.status == "RETRY_WAIT") & (BackgroundJobRecord.next_run_at <= now),
                (BackgroundJobRecord.status.in_(("CLAIMED", "RUNNING"))) & (BackgroundJobRecord.lease_expires_at < now),
            )
        )
        if tenant_id is not None:
            q = q.filter(BackgroundJobRecord.tenant_id == tenant_id.strip())
        q = q.order_by(BackgroundJobRecord.created_at.asc()).limit(1)
        if db.bind and db.bind.dialect.name == "postgresql":
            q = q.with_for_update(skip_locked=True)
        rec = q.first()
        if not rec:
            return None

        rec.status = "CLAIMED"
        rec.lease_owner = worker_id[:128]
        rec.lease_expires_at = lease_exp
        rec.fencing_token = int(rec.fencing_token) + 1
        rec.attempts = int(rec.attempts) + 1
        rec.updated_at = now
        db.commit()
        db.refresh(rec)
        return self._serialize(rec)

    def mark_running(self, db: Session, job_id: str, worker_id: str, fencing_token: int) -> bool:
        q = db.query(BackgroundJobRecord).filter_by(job_id=uuid.UUID(job_id))
        if db.bind and db.bind.dialect.name == "postgresql":
            q = q.with_for_update()
        rec = q.first()
        if not rec or rec.lease_owner != worker_id or int(rec.fencing_token) != int(fencing_token):
            return False
        if rec.status in ("CANCELLED", "COMPLETED", "DEAD_LETTER"):
            return False
        rec.status = "RUNNING"
        rec.updated_at = datetime.now(timezone.utc)
        db.commit()
        return True

    def complete_job(
        self, db: Session, job_id: str, worker_id: str, fencing_token: int, result: Dict[str, Any]
    ) -> bool:
        q = db.query(BackgroundJobRecord).filter_by(job_id=uuid.UUID(job_id))
        if db.bind and db.bind.dialect.name == "postgresql":
            q = q.with_for_update()
        rec = q.first()
        if not rec or rec.lease_owner != worker_id or int(rec.fencing_token) != int(fencing_token):
            return False
        if rec.status == "CANCELLED":
            return False
        rec.status = "COMPLETED"
        rec.result = result
        rec.lease_expires_at = None
        rec.updated_at = datetime.now(timezone.utc)
        outbox_service.enqueue_event(
            db,
            tenant_id=rec.tenant_id,
            event_type="job.completed",
            resource_type="distributed_job",
            resource_id=str(rec.job_id),
            correlation_id=rec.correlation_id,
            payload={"job_type": rec.job_type, "status": "COMPLETED"},
        )
        db.commit()
        return True

    def fail_or_retry_job(self, db: Session, job_id: str, worker_id: str, fencing_token: int, error_detail: str) -> str:
        rec = db.query(BackgroundJobRecord).filter_by(job_id=uuid.UUID(job_id)).first()
        if not rec or rec.lease_owner != worker_id or int(rec.fencing_token) != int(fencing_token):
            return "STALE_OWNER"
        now = datetime.now(timezone.utc)
        rec.error_detail = error_detail[:2000]
        rec.lease_expires_at = None
        if int(rec.attempts) >= int(rec.max_attempts):
            rec.status = "DEAD_LETTER"
        else:
            backoff = min(60, 2 ** min(int(rec.attempts), 5))
            rec.status = "RETRY_WAIT"
            rec.next_run_at = now + timedelta(seconds=backoff)
        rec.updated_at = now
        db.commit()
        return rec.status

    def cancel_job(self, db: Session, tenant_id: str, job_id: str) -> Dict[str, Any]:
        scope = (tenant_id or "default").strip()
        rec = db.query(BackgroundJobRecord).filter_by(job_id=uuid.UUID(job_id)).first()
        if not rec:
            raise KeyError(f"Job {job_id} not found")
        if scope != "default" and rec.tenant_id != scope:
            raise PermissionError("Cross-tenant job cancellation denied")
        if rec.status in ("COMPLETED", "DEAD_LETTER"):
            raise ValueError(f"Cannot cancel job in status {rec.status}")
        rec.status = "CANCELLED"
        rec.lease_expires_at = None
        rec.updated_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(rec)
        return self._serialize(rec)

    def _revalidate_actor_membership(self, db: Session, tenant_id: str, actor_username: str) -> None:
        u = db.query(User).filter_by(username=actor_username).first()
        if u is not None and not u.is_active:
            raise PermissionError("Actor account is inactive")
        if tenant_id == "default":
            return
        if u is None:
            raise PermissionError("Actor user record missing for tenant-scoped job")
        org = db.query(Organization).filter_by(slug=tenant_id).first()
        if not org or org.status != "ACTIVE":
            raise PermissionError("Organization is inactive or missing")
        mem = db.query(OrganizationMembership).filter_by(org_id=org.org_id, user_id=u.user_id, status="ACTIVE").first()
        if not mem:
            raise PermissionError("Actor organization membership revoked or suspended")

    def execute_claimed_job(self, db: Session, job: Dict[str, Any], worker_id: str) -> Dict[str, Any]:
        job_id = job["job_id"]
        fencing_token = int(job["fencing_token"])
        if not self.mark_running(db, job_id, worker_id, fencing_token):
            return {"status": "SKIPPED_STALE_OR_CANCELLED"}

        t0 = time.perf_counter()
        try:
            self._revalidate_actor_membership(db, job["tenant_id"], job["actor_username"])
            jtype = job["job_type"]
            payload = job.get("payload") or {}
            if jtype == "autonomous_workflow":
                from backend.app.autonomous.orchestrator import autonomous_orchestrator

                res = autonomous_orchestrator.start_or_get_workflow(
                    db=db,
                    tenant_id=job["tenant_id"],
                    actor_username=job["actor_username"],
                    correlation_id=job["correlation_id"],
                    idempotency_key=str(payload.get("idempotency_key") or job["idempotency_key"]),
                    requested_level=str(payload.get("requested_level") or "RECOMMEND"),
                    incident_id=payload.get("incident_id"),
                    target_entity=str(payload.get("target_entity") or "app_api"),
                    include_ai=bool(payload.get("include_ai", False)),
                )
            elif jtype == "outbox_dispatch":
                res = outbox_service.dispatch_pending(db, limit=int(payload.get("limit", 50)))
            elif jtype == "noop_health":
                res = {"ok": True, "worker_id": worker_id, "echo": payload}
            else:
                raise ValueError(f"Unsupported job_type '{jtype}'")

            res["latency_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
            self.complete_job(db, job_id, worker_id, fencing_token, res)
            return {"status": "COMPLETED", "result": res}
        except Exception as exc:
            next_status = self.fail_or_retry_job(db, job_id, worker_id, fencing_token, str(exc))
            return {"status": next_status, "error": str(exc)}

    def list_jobs(self, db: Session, tenant_id: str, limit: int = 50) -> List[Dict[str, Any]]:
        scope = (tenant_id or "default").strip()
        q = db.query(BackgroundJobRecord)
        if scope != "default":
            q = q.filter(BackgroundJobRecord.tenant_id == scope)
        rows = q.order_by(BackgroundJobRecord.created_at.desc()).limit(max(1, min(100, limit))).all()
        return [self._serialize(r) for r in rows]

    def get_queue_stats(self, db: Session) -> Dict[str, int]:
        return {
            "pending": db.query(BackgroundJobRecord).filter(BackgroundJobRecord.status == "PENDING").count(),
            "running": db.query(BackgroundJobRecord)
            .filter(BackgroundJobRecord.status.in_(("CLAIMED", "RUNNING")))
            .count(),
            "retry_wait": db.query(BackgroundJobRecord).filter(BackgroundJobRecord.status == "RETRY_WAIT").count(),
            "dead_letter": db.query(BackgroundJobRecord).filter(BackgroundJobRecord.status == "DEAD_LETTER").count(),
            "completed": db.query(BackgroundJobRecord).filter(BackgroundJobRecord.status == "COMPLETED").count(),
        }

    @staticmethod
    def _serialize(r: BackgroundJobRecord) -> Dict[str, Any]:
        return {
            "job_id": str(r.job_id),
            "tenant_id": r.tenant_id,
            "job_type": r.job_type,
            "idempotency_key": r.idempotency_key,
            "correlation_id": r.correlation_id,
            "actor_username": r.actor_username,
            "status": r.status,
            "payload": r.payload,
            "attempts": r.attempts,
            "max_attempts": r.max_attempts,
            "lease_owner": r.lease_owner,
            "fencing_token": r.fencing_token,
            "result": r.result,
            "error_detail": r.error_detail,
            "created_at": r.created_at.isoformat(),
            "updated_at": r.updated_at.isoformat(),
        }


distributed_job_service = DistributedJobService()
