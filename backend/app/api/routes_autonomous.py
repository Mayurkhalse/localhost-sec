"""
FastAPI Routes for Sprint 11 Autonomous Defense Intelligence (/api/v1/autonomous/*).
Enforces RBAC, tenant isolation, idempotency, bounded pagination, and advisory-only AI boundaries.
"""

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.ai_security.service import ai_security_service
from backend.app.auth.security import AuthenticatedUser, require_permission
from backend.app.autonomous.forecaster import attack_forecaster
from backend.app.autonomous.orchestrator import autonomous_orchestrator, autonomy_policy_service
from backend.app.autonomous.policy_evaluator import policy_evaluator
from backend.app.autonomous.strategy_evaluator import strategy_evaluator
from backend.db.postgres import get_db

router = APIRouter(prefix="/api/v1/autonomous", tags=["Autonomous Defense Intelligence"])


class ForecastRequest(BaseModel):
    incident_id: Optional[str] = Field(default=None, max_length=64)
    investigation_id: Optional[str] = Field(default=None, max_length=64)
    horizon_hours: int = Field(24, ge=1, le=168)


class StrategyEvalRequest(BaseModel):
    incident_id: Optional[str] = Field(default=None, max_length=64)
    investigation_id: Optional[str] = Field(default=None, max_length=64)


class PolicyEvalRequest(BaseModel):
    policy_version: str = Field(..., min_length=2, max_length=64)
    baseline_version: str = Field("baseline-v1", max_length=64)
    evaluation_dataset: str = Field("held_out_t1190_t1048", max_length=128)
    candidate_policy: Dict[str, Any] = Field(default_factory=dict)


class WorkflowStartRequest(BaseModel):
    idempotency_key: str = Field(..., min_length=3, max_length=128)
    requested_level: str = Field("RECOMMEND", max_length=32)
    incident_id: Optional[str] = Field(default=None, max_length=64)
    target_entity: str = Field("app_api", min_length=1, max_length=128)
    include_ai: bool = False


class AutonomyPolicyUpdateRequest(BaseModel):
    max_autonomy_level: str = Field(..., min_length=3, max_length=32)
    require_human_approval_for_execution: bool = True


class AutonomousExplainRequest(BaseModel):
    incident_id: str = Field(..., min_length=1, max_length=64)


@router.post("/forecasts/generate")
def generate_attack_forecasts(
    req: ForecastRequest,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("investigations:create")),
) -> List[Dict[str, Any]]:
    try:
        return attack_forecaster.generate_forecasts(
            db=db,
            tenant_id=user.tenant_id,
            actor_username=user.username,
            incident_id=req.incident_id,
            investigation_id=req.investigation_id,
            horizon_hours=req.horizon_hours,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/forecasts")
def list_attack_forecasts(
    limit: int = Query(25, ge=1, le=100),
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("incidents:view")),
) -> List[Dict[str, Any]]:
    return attack_forecaster.list_forecasts(db=db, tenant_id=user.tenant_id, limit=limit)


@router.post("/strategies/evaluate")
def evaluate_defense_strategies(
    req: StrategyEvalRequest,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("defense:recommend")),
) -> List[Dict[str, Any]]:
    try:
        return strategy_evaluator.evaluate_strategies(
            db=db,
            tenant_id=user.tenant_id,
            actor_username=user.username,
            incident_id=req.incident_id,
            investigation_id=req.investigation_id,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/strategies")
def list_strategy_evaluations(
    limit: int = Query(25, ge=1, le=100),
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("incidents:view")),
) -> List[Dict[str, Any]]:
    return strategy_evaluator.list_evaluations(db=db, tenant_id=user.tenant_id, limit=limit)


@router.post("/policies/evaluate")
def evaluate_adaptive_policy(
    req: PolicyEvalRequest,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("defense:recommend")),
) -> Dict[str, Any]:
    return policy_evaluator.evaluate_policy(
        db=db,
        tenant_id=user.tenant_id,
        actor_username=user.username,
        policy_version=req.policy_version,
        candidate_policy=req.candidate_policy,
        baseline_version=req.baseline_version,
        evaluation_dataset=req.evaluation_dataset,
    )


@router.post("/policies/{policy_eval_id}/promote")
def promote_adaptive_policy(
    policy_eval_id: str,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("organization:manage")),
) -> Dict[str, Any]:
    try:
        return policy_evaluator.promote_policy(
            db=db, tenant_id=user.tenant_id, policy_eval_id=policy_eval_id, actor_username=user.username
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/policies/{policy_eval_id}/rollback")
def rollback_adaptive_policy(
    policy_eval_id: str,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("organization:manage")),
) -> Dict[str, Any]:
    try:
        return policy_evaluator.rollback_policy(
            db=db, tenant_id=user.tenant_id, policy_eval_id=policy_eval_id, actor_username=user.username
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/policies")
def list_adaptive_policies(
    limit: int = Query(25, ge=1, le=100),
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("incidents:view")),
) -> List[Dict[str, Any]]:
    return policy_evaluator.list_policies(db=db, tenant_id=user.tenant_id, limit=limit)


@router.post("/workflows")
def start_autonomous_workflow(
    req: WorkflowStartRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("investigations:create")),
) -> Dict[str, Any]:
    corr_id = getattr(request.state, "correlation_id", "api")
    try:
        return autonomous_orchestrator.start_or_get_workflow(
            db=db,
            tenant_id=user.tenant_id,
            actor_username=user.username,
            correlation_id=corr_id,
            idempotency_key=req.idempotency_key,
            requested_level=req.requested_level,
            incident_id=req.incident_id,
            target_entity=req.target_entity,
            include_ai=req.include_ai,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/workflows")
def list_autonomous_workflows(
    limit: int = Query(25, ge=1, le=100),
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("incidents:view")),
) -> List[Dict[str, Any]]:
    return autonomous_orchestrator.list_workflows(db=db, tenant_id=user.tenant_id, limit=limit)


@router.get("/workflows/{workflow_id}")
def get_autonomous_workflow(
    workflow_id: str,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("incidents:view")),
) -> Dict[str, Any]:
    try:
        return autonomous_orchestrator.get_workflow(db=db, tenant_id=user.tenant_id, workflow_id=workflow_id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/workflows/{workflow_id}/cancel")
def cancel_autonomous_workflow(
    workflow_id: str,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("investigations:create")),
) -> Dict[str, Any]:
    try:
        return autonomous_orchestrator.cancel_workflow(
            db=db, tenant_id=user.tenant_id, workflow_id=workflow_id, actor_username=user.username
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/workflows/{workflow_id}/execute-approved")
def execute_approved_autonomous_workflow(
    workflow_id: str,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("defense:execute")),
) -> Dict[str, Any]:
    try:
        return autonomous_orchestrator.execute_approved_workflow(
            db=db, tenant_id=user.tenant_id, workflow_id=workflow_id, actor_username=user.username
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/autonomy-policy")
def get_autonomy_policy(
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("incidents:view")),
) -> Dict[str, Any]:
    return autonomy_policy_service.get_policy(db=db, tenant_id=user.tenant_id)


@router.put("/autonomy-policy")
def update_autonomy_policy(
    req: AutonomyPolicyUpdateRequest,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("organization:manage")),
) -> Dict[str, Any]:
    try:
        return autonomy_policy_service.update_policy(
            db=db,
            tenant_id=user.tenant_id,
            max_autonomy_level=req.max_autonomy_level,
            actor_username=user.username,
            require_human_approval_for_execution=req.require_human_approval_for_execution,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/explain")
def explain_autonomous_context(
    req: AutonomousExplainRequest,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("defense:propose")),
) -> Dict[str, Any]:
    from backend.app.api.routes_ai import _assert_incident_tenant_access

    _assert_incident_tenant_access(db, user, req.incident_id)
    try:
        res = ai_security_service.analyze_incident(
            db=db,
            incident_id=req.incident_id,
            requested_by_user_id=user.user_id,
            strict_evidence=True,
        )
        return res.model_dump()
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
