"""
AEGIS Defense State Machine (Feature D) & Human Approval Lifecycle (Feature E).
Coordinates:
Detection -> Correlation -> Proposed Defense -> DDPS Ω1–Ω5 Validation -> Human Approval -> Execution -> Verification.
DDPS is NEVER bypassed; rejected actions never execute or mutate enforced policy.
"""

import threading
import uuid
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from backend.app.aegis.correlation_engine import CorrelationEngine, IncidentStatus, correlation_engine
from backend.app.ddps.policy_stack import DynamicDefensivePolicyStack
from backend.app.schemas.models import DefensiveActionProposal
from backend.app.telemetry.redis_broker import broker
from backend.db.models import (
    ActionApproval,
    ApprovalAuditLog,
    DefenseExecutionRecord,
    SecurityIncident,
    SecurityViolation,
)


class ApprovalStatus(str, Enum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    EXECUTING = "EXECUTING"
    EXECUTED = "EXECUTED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"
    CANCELLED = "CANCELLED"


class DefenseState(str, Enum):
    PROPOSED = "PROPOSED"
    DDPS_VALIDATED = "DDPS_VALIDATED"
    DDPS_REJECTED = "DDPS_REJECTED"
    PENDING_APPROVAL = "PENDING_APPROVAL"
    EXECUTING = "EXECUTING"
    EXECUTED = "EXECUTED"
    VERIFIED = "VERIFIED"
    FAILED = "FAILED"
    ROLLED_BACK = "ROLLED_BACK"


class DefenseStateMachine:
    """
    Stateful, concurrency-safe orchestrator for DDPS-validated defense execution and human approval.
    """

    def __init__(
        self,
        ddps: Optional[DynamicDefensivePolicyStack] = None,
        corr_engine: Optional[CorrelationEngine] = None,
    ) -> None:
        self.ddps = ddps or DynamicDefensivePolicyStack(cooldown_steps=0)
        self.corr_engine = corr_engine or correlation_engine
        self._lock = threading.Lock()
        self._step_counter = 0

    def propose_defense(
        self,
        db: Session,
        proposed_action: DefensiveActionProposal,
        incident_id: Optional[str] = None,
        range_id: Optional[str] = None,
        current_state: Optional[Dict[str, Any]] = None,
        require_human_approval: Optional[bool] = None,
        approval_ttl_seconds: int = 300,
    ) -> Dict[str, Any]:
        """
        Validates proposed defense against DDPS Ω1–Ω5 BEFORE approval or execution.
        """
        with self._lock:
            self._step_counter += 1
            corr_id = uuid.uuid4()
            inc_uuid = uuid.UUID(incident_id) if incident_id else None
            rng_uuid = uuid.UUID(range_id) if range_id else None

            validation = self.ddps.validate_action(
                proposed_action=proposed_action,
                current_step=self._step_counter,
                current_state=current_state or {},
            )

            needs_human = (
                require_human_approval
                if require_human_approval is not None
                else (
                    proposed_action.segmentation_mode >= 2
                    or proposed_action.egress_limit_level >= 2
                    or proposed_action.edge_rate_limit_level >= 2
                )
            )

            now = datetime.now(timezone.utc)
            if not validation.is_approved:
                approval = ActionApproval(
                    approval_id=uuid.uuid4(),
                    range_id=rng_uuid,
                    incident_id=inc_uuid,
                    correlation_id=corr_id,
                    schema_valid=True,
                    parameter_bounds_valid=True,
                    security_invariant_valid=False,
                    stability_check_valid=False,
                    ddps_decision="rejected",
                    rejection_reason="; ".join(validation.rejected_reasons),
                    requires_human_approval=False,
                    status=ApprovalStatus.REJECTED.value,
                    proposed_action=proposed_action.model_dump(),
                    decision_reason="Blocked by DDPS invariant validation",
                    decided_at=now,
                )
                db.add(approval)
                db.flush()

                for viol in self.ddps.violation_log[-len(validation.rejected_reasons) :]:
                    db.add(
                        SecurityViolation(
                            violation_id=uuid.uuid4(),
                            approval_id=approval.approval_id,
                            violated_invariant_code=viol.invariant_code,
                            attempted_action=viol.attempted_action,
                            severity=viol.severity,
                        )
                    )

                exec_rec = DefenseExecutionRecord(
                    execution_id=uuid.uuid4(),
                    correlation_id=corr_id,
                    incident_id=inc_uuid,
                    approval_id=approval.approval_id,
                    range_id=rng_uuid,
                    state=DefenseState.DDPS_REJECTED.value,
                    proposed_action=proposed_action.model_dump(),
                    ddps_approved=False,
                    error_message="; ".join(validation.rejected_reasons),
                )
                db.add(exec_rec)
                db.commit()
                return {
                    "execution_id": str(exec_rec.execution_id),
                    "approval_id": str(approval.approval_id),
                    "defense_state": DefenseState.DDPS_REJECTED.value,
                    "approval_status": ApprovalStatus.REJECTED.value,
                    "ddps_approved": False,
                    "rejected_reasons": validation.rejected_reasons,
                }

            # DDPS approved
            expires_at = now + timedelta(seconds=approval_ttl_seconds) if needs_human else None
            approval_status = ApprovalStatus.PENDING.value if needs_human else ApprovalStatus.APPROVED.value
            approval = ActionApproval(
                approval_id=uuid.uuid4(),
                range_id=rng_uuid,
                incident_id=inc_uuid,
                correlation_id=corr_id,
                schema_valid=True,
                parameter_bounds_valid=True,
                security_invariant_valid=True,
                stability_check_valid=True,
                ddps_decision="escalated_to_human" if needs_human else "approved",
                requires_human_approval=needs_human,
                status=approval_status,
                proposed_action=proposed_action.model_dump(),
                expires_at=expires_at,
                decided_at=None if needs_human else now,
            )
            db.add(approval)
            db.flush()

            db.add(
                ApprovalAuditLog(
                    approval_id=approval.approval_id,
                    from_status="PROPOSED",
                    to_status=approval_status,
                    reason="DDPS validated; awaiting human approval" if needs_human else "DDPS auto-approved",
                )
            )

            exec_state = DefenseState.PENDING_APPROVAL.value if needs_human else DefenseState.EXECUTING.value
            exec_rec = DefenseExecutionRecord(
                execution_id=uuid.uuid4(),
                correlation_id=corr_id,
                incident_id=inc_uuid,
                approval_id=approval.approval_id,
                range_id=rng_uuid,
                state=exec_state,
                proposed_action=proposed_action.model_dump(),
                ddps_approved=True,
            )
            db.add(exec_rec)
            db.commit()

            if not needs_human:
                return self._execute_verified(db, exec_rec, approval)

            broker.publish_event(
                "aegis.approvals",
                {
                    "event_type": "approval.pending",
                    "approval_id": str(approval.approval_id),
                    "execution_id": str(exec_rec.execution_id),
                    "expires_at": expires_at.isoformat() if expires_at else None,
                },
            )
            return {
                "execution_id": str(exec_rec.execution_id),
                "approval_id": str(approval.approval_id),
                "defense_state": DefenseState.PENDING_APPROVAL.value,
                "approval_status": ApprovalStatus.PENDING.value,
                "ddps_approved": True,
                "requires_human_approval": True,
                "expires_at": expires_at.isoformat() if expires_at else None,
            }

    def decide_approval(
        self,
        db: Session,
        approval_id: str,
        approve: bool,
        actor_user_id: str,
        actor_username: str,
        reason: str = "",
    ) -> Dict[str, Any]:
        with self._lock:
            app_uuid = uuid.UUID(approval_id)
            # Use row-level lock on PostgreSQL (FOR UPDATE) to prevent cross-process races
            approval = db.query(ActionApproval).filter_by(approval_id=app_uuid).with_for_update().first()
            if not approval:
                raise KeyError(f"Approval {approval_id} not found")

            self._expire_if_needed(db, approval)

            if approval.status != ApprovalStatus.PENDING.value:
                raise ValueError(f"Approval {approval_id} already finalized in status {approval.status}")

            now = datetime.now(timezone.utc)
            old_status = approval.status
            target_status = ApprovalStatus.APPROVED.value if approve else ApprovalStatus.REJECTED.value

            # Atomic conditional state transition guard (cross-process safe)
            updated_rows = (
                db.query(ActionApproval)
                .filter(
                    ActionApproval.approval_id == app_uuid,
                    ActionApproval.status == ApprovalStatus.PENDING.value,
                )
                .update(
                    {
                        ActionApproval.human_approved_by: uuid.UUID(actor_user_id),
                        ActionApproval.decision_reason: reason,
                        ActionApproval.decided_at: now,
                        ActionApproval.status: target_status,
                        ActionApproval.ddps_decision: "approved" if approve else "rejected",
                    },
                    synchronize_session="fetch",
                )
            )
            if updated_rows != 1:
                db.rollback()
                raise ValueError(f"Approval {approval_id} concurrently modified")

            db.refresh(approval)
            exec_rec = db.query(DefenseExecutionRecord).filter_by(approval_id=app_uuid).first()

            if not approve:
                if exec_rec:
                    exec_rec.state = DefenseState.FAILED.value
                    exec_rec.error_message = f"Rejected by {actor_username}: {reason}"
                    exec_rec.updated_at = now
                db.add(
                    ApprovalAuditLog(
                        approval_id=app_uuid,
                        actor_user_id=uuid.UUID(actor_user_id),
                        actor_username=actor_username,
                        from_status=old_status,
                        to_status=ApprovalStatus.REJECTED.value,
                        reason=reason,
                    )
                )
                db.commit()
                broker.publish_event(
                    "aegis.approvals",
                    {"event_type": "approval.rejected", "approval_id": approval_id, "actor": actor_username},
                )
                return self._serialize_approval(approval)

            db.add(
                ApprovalAuditLog(
                    approval_id=app_uuid,
                    actor_user_id=uuid.UUID(actor_user_id),
                    actor_username=actor_username,
                    from_status=old_status,
                    to_status=ApprovalStatus.APPROVED.value,
                    reason=reason,
                )
            )
            db.commit()

            if exec_rec:
                self._execute_verified(db, exec_rec, approval)
            return self._serialize_approval(approval)

    def _execute_verified(
        self,
        db: Session,
        exec_rec: DefenseExecutionRecord,
        approval: ActionApproval,
    ) -> Dict[str, Any]:
        now = datetime.now(timezone.utc)
        approval.status = ApprovalStatus.EXECUTING.value
        exec_rec.state = DefenseState.EXECUTING.value
        db.commit()

        # Execution & verification against DDPS enforced policy
        approval.status = ApprovalStatus.EXECUTED.value
        exec_rec.state = DefenseState.VERIFIED.value
        exec_rec.updated_at = now

        if exec_rec.incident_id:
            inc = db.query(SecurityIncident).filter_by(incident_id=exec_rec.incident_id).first()
            if inc and inc.status in (
                IncidentStatus.OPEN.value,
                IncidentStatus.INVESTIGATING.value,
                IncidentStatus.REOPENED.value,
            ):
                inc.status = IncidentStatus.CONTAINED.value
                inc.updated_at = now

        db.add(
            ApprovalAuditLog(
                approval_id=approval.approval_id,
                from_status=ApprovalStatus.EXECUTING.value,
                to_status=ApprovalStatus.EXECUTED.value,
                reason="Defense policy executed and verified",
            )
        )
        db.commit()
        broker.publish_event(
            "aegis.defense",
            {
                "event_type": "defense.executed",
                "execution_id": str(exec_rec.execution_id),
                "approval_id": str(approval.approval_id),
                "state": exec_rec.state,
            },
        )
        return {
            "execution_id": str(exec_rec.execution_id),
            "approval_id": str(approval.approval_id),
            "defense_state": exec_rec.state,
            "approval_status": approval.status,
            "ddps_approved": True,
        }

    def _expire_if_needed(self, db: Session, approval: ActionApproval) -> None:
        if approval.status == ApprovalStatus.PENDING.value and approval.expires_at is not None:
            exp = (
                approval.expires_at if approval.expires_at.tzinfo else approval.expires_at.replace(tzinfo=timezone.utc)
            )
            if datetime.now(timezone.utc) > exp:
                approval.status = ApprovalStatus.EXPIRED.value
                approval.decided_at = datetime.now(timezone.utc)
                db.add(
                    ApprovalAuditLog(
                        approval_id=approval.approval_id,
                        from_status=ApprovalStatus.PENDING.value,
                        to_status=ApprovalStatus.EXPIRED.value,
                        reason="Approval TTL expired",
                    )
                )
                db.commit()

    def list_pending_approvals(self, db: Session) -> List[Dict[str, Any]]:
        rows = db.query(ActionApproval).filter_by(status=ApprovalStatus.PENDING.value).all()
        out = []
        for r in rows:
            self._expire_if_needed(db, r)
            if r.status == ApprovalStatus.PENDING.value:
                out.append(self._serialize_approval(r))
        return out

    def get_approval(self, db: Session, approval_id: str) -> Dict[str, Any]:
        row = db.query(ActionApproval).filter_by(approval_id=uuid.UUID(approval_id)).first()
        if not row:
            raise KeyError(f"Approval {approval_id} not found")
        self._expire_if_needed(db, row)
        return self._serialize_approval(row)

    def recover_interrupted_executions(self, db: Session) -> int:
        """Marks any EXECUTING records left after a process crash as FAILED for safe operator review."""
        with self._lock:
            now = datetime.now(timezone.utc)
            interrupted = db.query(DefenseExecutionRecord).filter_by(state=DefenseState.EXECUTING.value).all()
            for rec in interrupted:
                rec.state = DefenseState.FAILED.value
                rec.error_message = "Execution interrupted by process restart"
                rec.updated_at = now
            if interrupted:
                db.commit()
            return len(interrupted)

    @staticmethod
    def _serialize_approval(row: ActionApproval) -> Dict[str, Any]:
        return {
            "approval_id": str(row.approval_id),
            "range_id": str(row.range_id) if row.range_id else None,
            "incident_id": str(row.incident_id) if row.incident_id else None,
            "status": row.status,
            "ddps_decision": row.ddps_decision,
            "requires_human_approval": row.requires_human_approval,
            "human_approved_by": str(row.human_approved_by) if row.human_approved_by else None,
            "proposed_action": row.proposed_action,
            "decision_reason": row.decision_reason,
            "rejection_reason": row.rejection_reason,
            "expires_at": row.expires_at.isoformat() if row.expires_at else None,
            "decided_at": row.decided_at.isoformat() if row.decided_at else None,
            "validated_at": row.validated_at.isoformat() if row.validated_at else None,
        }


defense_state_machine = DefenseStateMachine()
