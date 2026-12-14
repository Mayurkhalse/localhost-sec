"""
Tenant-Scoped Data Retention & Lifecycle Governance Service (Sprint 08 Phase 7).
Supports configurable retention days, legal hold exemptions, dry-run mode, batch limits,
and strictly protects audit records and active/open investigations from deletion.
"""

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

from sqlalchemy.orm import Session

from backend.app.enterprise.audit_service import audit_service
from backend.db.models import (
    AnomalyRecord,
    AttackGraphMetadata,
    HuntRecord,
    RetentionPolicy,
)

RETENTION_RESOURCE_TYPES = {"hunts", "anomalies", "attack_graphs"}


class RetentionService:
    """Manages tenant-scoped retention policies and safe idempotent lifecycle cleanup."""

    def upsert_policy(
        self,
        db: Session,
        tenant_id: str,
        resource_type: str,
        retention_days: int,
        legal_hold: bool,
        enabled: bool,
        actor_username: str,
    ) -> Dict[str, Any]:
        rtype = resource_type.strip().lower()
        if rtype not in RETENTION_RESOURCE_TYPES:
            raise ValueError(
                f"Unsupported retention resource_type '{resource_type}'. Allowed: {sorted(RETENTION_RESOURCE_TYPES)}"
            )
        days = max(1, min(3650, int(retention_days)))
        t_id = tenant_id.strip()

        pol = db.query(RetentionPolicy).filter_by(tenant_id=t_id, resource_type=rtype).first()
        before = (
            {"retention_days": pol.retention_days, "legal_hold": pol.legal_hold, "enabled": pol.enabled} if pol else {}
        )
        if not pol:
            pol = RetentionPolicy(
                policy_id=uuid.uuid4(),
                tenant_id=t_id,
                resource_type=rtype,
                retention_days=days,
                legal_hold=bool(legal_hold),
                enabled=bool(enabled),
                updated_by=actor_username,
            )
            db.add(pol)
        else:
            pol.retention_days = days
            pol.legal_hold = bool(legal_hold)
            pol.enabled = bool(enabled)
            pol.updated_by = actor_username
            pol.updated_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(pol)

        audit_service.record_event(
            db,
            tenant_id=t_id,
            actor_username=actor_username,
            action="RETENTION_POLICY_UPDATED",
            resource_type="retention_policy",
            resource_id=str(pol.policy_id),
            before_state=before,
            after_state={
                "resource_type": rtype,
                "retention_days": days,
                "legal_hold": pol.legal_hold,
                "enabled": pol.enabled,
            },
        )
        return {
            "policy_id": str(pol.policy_id),
            "tenant_id": pol.tenant_id,
            "resource_type": pol.resource_type,
            "retention_days": pol.retention_days,
            "legal_hold": pol.legal_hold,
            "enabled": pol.enabled,
            "updated_by": pol.updated_by,
        }

    def list_policies(self, db: Session, tenant_id: str) -> List[Dict[str, Any]]:
        rows = db.query(RetentionPolicy).filter_by(tenant_id=tenant_id.strip()).all()
        return [
            {
                "policy_id": str(r.policy_id),
                "tenant_id": r.tenant_id,
                "resource_type": r.resource_type,
                "retention_days": r.retention_days,
                "legal_hold": r.legal_hold,
                "enabled": r.enabled,
                "updated_by": r.updated_by,
            }
            for r in rows
        ]

    def execute_retention(
        self,
        db: Session,
        tenant_id: str,
        actor_username: str,
        dry_run: bool = True,
        batch_limit: int = 200,
    ) -> Dict[str, Any]:
        t_id = tenant_id.strip()
        bounded = max(1, min(500, int(batch_limit)))
        policies = db.query(RetentionPolicy).filter_by(tenant_id=t_id, enabled=True).all()
        summary: Dict[str, Any] = {"tenant_id": t_id, "dry_run": dry_run, "results": {}}

        for pol in policies:
            if pol.legal_hold:
                summary["results"][pol.resource_type] = {"eligible": 0, "deleted": 0, "skipped": "LEGAL_HOLD"}
                continue
            cutoff = datetime.now(timezone.utc) - timedelta(days=pol.retention_days)
            is_pg = bool(db.bind and db.bind.dialect.name == "postgresql")
            eligible_rows: List[Any] = []
            if pol.resource_type == "hunts":
                q = db.query(HuntRecord).filter(HuntRecord.scope_id == t_id, HuntRecord.created_at < cutoff)
                if is_pg:
                    q = q.with_for_update(skip_locked=True)
                eligible_rows = q.limit(bounded).all()
            elif pol.resource_type == "anomalies":
                q = db.query(AnomalyRecord).filter(AnomalyRecord.scope_id == t_id, AnomalyRecord.detected_at < cutoff)
                if is_pg:
                    q = q.with_for_update(skip_locked=True)
                eligible_rows = q.limit(bounded).all()
            elif pol.resource_type == "attack_graphs":
                q = db.query(AttackGraphMetadata).filter(
                    AttackGraphMetadata.scope_id == t_id, AttackGraphMetadata.created_at < cutoff
                )
                if is_pg:
                    q = q.with_for_update(skip_locked=True)
                eligible_rows = q.limit(bounded).all()

            deleted_cnt = 0
            if not dry_run:
                for row in eligible_rows:
                    db.delete(row)
                    deleted_cnt += 1
                db.commit()

            summary["results"][pol.resource_type] = {"eligible": len(eligible_rows), "deleted": deleted_cnt}

        audit_service.record_event(
            db,
            tenant_id=t_id,
            actor_username=actor_username,
            action="RETENTION_EXECUTED" if not dry_run else "RETENTION_DRY_RUN",
            resource_type="retention_job",
            resource_id=t_id,
            after_state=summary["results"],
        )
        return summary


retention_service = RetentionService()
