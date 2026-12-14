"""
Autonomous Investigation Orchestrator & Controlled Autonomy Policy (Sprint 11).
Coordinates AEGIS, Threat Intel, Threat Hunting, Attack Graph, Forecasting,
Strategy Evaluation, AI Reasoning, DDPS Ω1-Ω5, and Human Approval with durable PostgreSQL state.
"""

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from backend.app.aegis.defense_state_machine import defense_state_machine
from backend.app.autonomous.forecaster import attack_forecaster
from backend.app.autonomous.strategy_evaluator import strategy_evaluator
from backend.app.enterprise.audit_service import audit_service
from backend.app.schemas.models import DefensiveActionProposal
from backend.app.threat_hunting.investigation_service import investigation_service
from backend.db.models import (
    ActionApproval,
    AutonomousWorkflowRecord,
    AutonomyPolicyRecord,
    SecurityIncident,
)

AUTONOMY_ORDER: Dict[str, int] = {
    "OBSERVE": 0,
    "INVESTIGATE": 1,
    "RECOMMEND": 2,
    "REQUEST_APPROVAL": 3,
    "EXECUTE_APPROVED": 4,
}


class AutonomyPolicyService:
    """Manages per-tenant autonomy ceiling and mandatory human approval policy."""

    def get_policy(self, db: Session, tenant_id: str) -> Dict[str, Any]:
        scope = (tenant_id or "default").strip()
        rec = db.query(AutonomyPolicyRecord).filter_by(tenant_id=scope).first()
        if not rec:
            return {
                "tenant_id": scope,
                "max_autonomy_level": "REQUEST_APPROVAL",
                "require_human_approval_for_execution": True,
                "updated_by": "system_default",
                "updated_at": None,
            }
        return self._serialize(rec)

    def update_policy(
        self,
        db: Session,
        tenant_id: str,
        max_autonomy_level: str,
        actor_username: str,
        require_human_approval_for_execution: bool = True,
    ) -> Dict[str, Any]:
        scope = (tenant_id or "default").strip()
        lvl = max_autonomy_level.strip().upper()
        if lvl not in AUTONOMY_ORDER:
            raise ValueError(f"Invalid autonomy level '{max_autonomy_level}'")
        if not require_human_approval_for_execution:
            raise ValueError("Human approval cannot be disabled for consequential defense execution")

        rec = db.query(AutonomyPolicyRecord).filter_by(tenant_id=scope).first()
        before = {"max_autonomy_level": rec.max_autonomy_level} if rec else {}
        now = datetime.now(timezone.utc)
        if not rec:
            rec = AutonomyPolicyRecord(
                policy_id=uuid.uuid4(),
                tenant_id=scope,
                max_autonomy_level=lvl,
                require_human_approval_for_execution=True,
                updated_by=actor_username,
                updated_at=now,
            )
            db.add(rec)
        else:
            rec.max_autonomy_level = lvl
            rec.require_human_approval_for_execution = True
            rec.updated_by = actor_username
            rec.updated_at = now
        db.commit()
        db.refresh(rec)
        audit_service.record_event(
            db,
            tenant_id=scope,
            actor_username=actor_username,
            action="AUTONOMY_POLICY_UPDATED",
            resource_type="autonomy_policy",
            resource_id=str(rec.policy_id),
            before_state=before,
            after_state={"max_autonomy_level": lvl, "require_human_approval_for_execution": True},
        )
        return self._serialize(rec)

    @staticmethod
    def _serialize(r: AutonomyPolicyRecord) -> Dict[str, Any]:
        return {
            "policy_id": str(r.policy_id),
            "tenant_id": r.tenant_id,
            "max_autonomy_level": r.max_autonomy_level,
            "require_human_approval_for_execution": r.require_human_approval_for_execution,
            "updated_by": r.updated_by,
            "updated_at": r.updated_at.isoformat() if r.updated_at else None,
        }


class AutonomousInvestigationOrchestrator:
    """Durable PostgreSQL-backed investigation & controlled-autonomy orchestrator."""

    def start_or_get_workflow(
        self,
        db: Session,
        tenant_id: str,
        actor_username: str,
        correlation_id: str,
        idempotency_key: str,
        requested_level: str = "RECOMMEND",
        incident_id: Optional[str] = None,
        target_entity: str = "app_api",
        include_ai: bool = False,
    ) -> Dict[str, Any]:
        scope = (tenant_id or "default").strip()
        idem = (idempotency_key or "").strip()[:128]
        if not idem:
            raise ValueError("idempotency_key is required")

        # Idempotent lookup within tenant scope
        existing = db.query(AutonomousWorkflowRecord).filter_by(tenant_id=scope, idempotency_key=idem).first()
        if existing:
            return self._serialize(existing)

        lvl = requested_level.strip().upper()
        if lvl not in AUTONOMY_ORDER:
            raise ValueError(f"Invalid autonomy level '{requested_level}'")

        # Enforce server-side autonomy ceiling
        pol = autonomy_policy_service.get_policy(db, scope)
        max_lvl = pol["max_autonomy_level"]
        if AUTONOMY_ORDER[lvl] > AUTONOMY_ORDER[max_lvl]:
            raise PermissionError(f"Requested autonomy '{lvl}' exceeds tenant ceiling '{max_lvl}'")

        inc_uuid: Optional[uuid.UUID] = None
        if incident_id:
            inc_uuid = uuid.UUID(incident_id)
            inc = db.query(SecurityIncident).filter_by(incident_id=inc_uuid).first()
            if not inc:
                raise KeyError(f"Incident {incident_id} not found")
            if scope != "default" and not (inc.correlation_key or "").startswith(f"{scope}:"):
                raise PermissionError("Cross-tenant incident access denied")

        now = datetime.now(timezone.utc)
        wf = AutonomousWorkflowRecord(
            workflow_id=uuid.uuid4(),
            tenant_id=scope,
            correlation_id=correlation_id,
            idempotency_key=idem,
            incident_id=inc_uuid,
            autonomy_level=lvl,
            status="QUEUED",
            steps_completed=[],
            partial_results={},
            created_by=actor_username,
            created_at=now,
            updated_at=now,
        )
        db.add(wf)
        db.commit()
        db.refresh(wf)

        steps: List[str] = []
        partials: Dict[str, Any] = {}
        try:
            wf.status = "RUNNING"
            wf.updated_at = datetime.now(timezone.utc)
            db.commit()

            # Step 1 (OBSERVE+): Create & run cross-domain Investigation
            inv_rep = investigation_service.run_investigation(
                db=db,
                title=f"Autonomous Workflow ({lvl}): {target_entity}",
                target_entity=target_entity,
                initiated_by=actor_username,
                incident_id=incident_id,
                scope_id=scope,
                include_ai=include_ai,
            )
            inv_id = inv_rep.investigation_id
            wf.investigation_id = uuid.UUID(inv_id)
            steps.append("investigation_correlated")
            partials["investigation_id"] = inv_id
            partials["risk_score"] = inv_rep.risk_score

            # Step 2 (INVESTIGATE+): Generate persisted attack progression forecasts
            if AUTONOMY_ORDER[lvl] >= AUTONOMY_ORDER["INVESTIGATE"]:
                forecasts = attack_forecaster.generate_forecasts(
                    db=db,
                    tenant_id=scope,
                    actor_username=actor_username,
                    incident_id=incident_id,
                    investigation_id=inv_id,
                )
                steps.append("progression_forecasted")
                partials["forecast_count"] = len(forecasts)

            # Step 3 (RECOMMEND+): Evaluate candidate defense strategies under DDPS
            top_strategy: Optional[Dict[str, Any]] = None
            if AUTONOMY_ORDER[lvl] >= AUTONOMY_ORDER["RECOMMEND"]:
                strats = strategy_evaluator.evaluate_strategies(
                    db=db,
                    tenant_id=scope,
                    actor_username=actor_username,
                    incident_id=incident_id,
                    investigation_id=inv_id,
                )
                steps.append("strategies_evaluated")
                partials["strategies_count"] = len(strats)
                allowed = [s for s in strats if s["ddps_allowed"]]
                if allowed:
                    top_strategy = allowed[0]
                    partials["top_strategy"] = top_strategy["strategy_name"]

            # Step 4 (REQUEST_APPROVAL+): Submit proposal to Human Approval queue (never auto-executes)
            if AUTONOMY_ORDER[lvl] >= AUTONOMY_ORDER["REQUEST_APPROVAL"] and top_strategy:
                proposal = DefensiveActionProposal(**top_strategy["candidate_strategy"])
                prop_res = defense_state_machine.propose_defense(
                    db=db,
                    proposed_action=proposal,
                    incident_id=incident_id,
                    current_state={"tier": 0},
                    require_human_approval=True,
                )
                wf.approval_id = prop_res.get("approval_id")
                steps.append("approval_requested")
                wf.status = "WAITING_FOR_APPROVAL" if wf.approval_id else "COMPLETED"
            else:
                wf.status = "COMPLETED"

            wf.steps_completed = steps
            wf.partial_results = partials
            wf.updated_at = datetime.now(timezone.utc)
            db.commit()
            db.refresh(wf)
        except Exception as exc:
            db.rollback()
            wf_reload = db.query(AutonomousWorkflowRecord).filter_by(workflow_id=wf.workflow_id).first()
            if wf_reload:
                wf_reload.status = "FAILED"
                wf_reload.steps_completed = steps
                wf_reload.partial_results = partials
                wf_reload.error_detail = str(exc)[:500]
                wf_reload.updated_at = datetime.now(timezone.utc)
                db.commit()
                db.refresh(wf_reload)
                wf = wf_reload

        audit_service.record_event(
            db,
            tenant_id=scope,
            actor_username=actor_username,
            action="AUTONOMOUS_WORKFLOW_UPDATED",
            resource_type="autonomous_workflow",
            resource_id=str(wf.workflow_id),
            correlation_id=correlation_id,
            after_state={"status": wf.status, "autonomy_level": lvl, "steps": wf.steps_completed},
        )
        return self._serialize(wf)

    def cancel_workflow(self, db: Session, tenant_id: str, workflow_id: str, actor_username: str) -> Dict[str, Any]:
        scope = (tenant_id or "default").strip()
        wf = db.query(AutonomousWorkflowRecord).filter_by(workflow_id=uuid.UUID(workflow_id)).first()
        if not wf:
            raise KeyError(f"Workflow {workflow_id} not found")
        if scope != "default" and wf.tenant_id != scope:
            raise PermissionError("Cross-tenant workflow access denied")
        if wf.status in ("COMPLETED", "CANCELLED"):
            raise ValueError(f"Workflow in status '{wf.status}' cannot be cancelled")

        wf.status = "CANCELLED"
        wf.updated_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(wf)
        audit_service.record_event(
            db,
            tenant_id=wf.tenant_id,
            actor_username=actor_username,
            action="AUTONOMOUS_WORKFLOW_CANCELLED",
            resource_type="autonomous_workflow",
            resource_id=str(wf.workflow_id),
        )
        return self._serialize(wf)

    def execute_approved_workflow(
        self, db: Session, tenant_id: str, workflow_id: str, actor_username: str
    ) -> Dict[str, Any]:
        scope = (tenant_id or "default").strip()
        q = db.query(AutonomousWorkflowRecord).filter_by(workflow_id=uuid.UUID(workflow_id))
        if db.bind and db.bind.dialect.name == "postgresql":
            q = q.with_for_update()
        wf = q.first()
        if not wf:
            raise KeyError(f"Workflow {workflow_id} not found")
        if scope != "default" and wf.tenant_id != scope:
            raise PermissionError("Cross-tenant workflow execution denied")

        pol = autonomy_policy_service.get_policy(db, wf.tenant_id)
        if pol["max_autonomy_level"] != "EXECUTE_APPROVED":
            raise PermissionError("Tenant autonomy policy does not permit EXECUTE_APPROVED")
        if wf.execution_id:
            raise ValueError("Workflow defense action has already been executed (replay prevented)")
        if not wf.approval_id:
            raise ValueError("Workflow has no associated Human Approval record")

        app_row = db.query(ActionApproval).filter_by(approval_id=uuid.UUID(wf.approval_id)).first()
        if not app_row:
            raise KeyError("Associated approval record not found")
        if app_row.status == "PENDING":
            raise PermissionError("Human approval is still PENDING")
        if app_row.status in ("REJECTED", "EXPIRED"):
            raise PermissionError(f"Cannot execute workflow with {app_row.status} approval")

        # Mark workflow completed & link execution_id (approve_and_execute already executed via DefenseStateMachine)
        wf.execution_id = wf.approval_id
        if "approved_execution_verified" not in wf.steps_completed:
            wf.steps_completed = [*wf.steps_completed, "approved_execution_verified"]
        wf.status = "COMPLETED"
        wf.updated_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(wf)

        audit_service.record_event(
            db,
            tenant_id=wf.tenant_id,
            actor_username=actor_username,
            action="AUTONOMOUS_WORKFLOW_EXECUTED",
            resource_type="autonomous_workflow",
            resource_id=str(wf.workflow_id),
            after_state={"approval_id": wf.approval_id, "status": wf.status},
        )
        return self._serialize(wf)

    def list_workflows(self, db: Session, tenant_id: str, limit: int = 50) -> List[Dict[str, Any]]:
        scope = (tenant_id or "default").strip()
        q = db.query(AutonomousWorkflowRecord)
        if scope != "default":
            q = q.filter(AutonomousWorkflowRecord.tenant_id == scope)
        rows = q.order_by(AutonomousWorkflowRecord.created_at.desc()).limit(max(1, min(100, limit))).all()
        return [self._serialize(r) for r in rows]

    def get_workflow(self, db: Session, tenant_id: str, workflow_id: str) -> Dict[str, Any]:
        scope = (tenant_id or "default").strip()
        wf = db.query(AutonomousWorkflowRecord).filter_by(workflow_id=uuid.UUID(workflow_id)).first()
        if not wf:
            raise KeyError(f"Workflow {workflow_id} not found")
        if scope != "default" and wf.tenant_id != scope:
            raise PermissionError("Cross-tenant workflow access denied")
        return self._serialize(wf)

    @staticmethod
    def _serialize(r: AutonomousWorkflowRecord) -> Dict[str, Any]:
        return {
            "workflow_id": str(r.workflow_id),
            "tenant_id": r.tenant_id,
            "correlation_id": r.correlation_id,
            "idempotency_key": r.idempotency_key,
            "incident_id": str(r.incident_id) if r.incident_id else None,
            "investigation_id": str(r.investigation_id) if r.investigation_id else None,
            "autonomy_level": r.autonomy_level,
            "status": r.status,
            "steps_completed": r.steps_completed,
            "partial_results": r.partial_results,
            "error_detail": r.error_detail,
            "approval_id": r.approval_id,
            "execution_id": r.execution_id,
            "created_by": r.created_by,
            "created_at": r.created_at.isoformat(),
            "updated_at": r.updated_at.isoformat(),
        }


autonomy_policy_service = AutonomyPolicyService()
autonomous_orchestrator = AutonomousInvestigationOrchestrator()
