"""
Threat Intelligence, Detection Rule Management, MITRE Coverage & Observability API (/api/v1/intelligence/*).
Protected by RBAC.
"""

from typing import Any, Dict, List

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.app.aegis.detection_engine import detection_engine
from backend.app.ai_security.mitre_context import get_mitre_coverage_matrix
from backend.app.auth.security import AuthenticatedUser, require_permission
from backend.app.enterprise.audit_service import audit_service
from backend.app.intelligence.provider import VALID_INDICATOR_TYPES
from backend.app.intelligence.service import intel_service
from backend.db.postgres import get_db

router = APIRouter(prefix="/api/v1/intelligence", tags=["Threat Intelligence & Detection Rules"])


class ToggleRuleRequest(BaseModel):
    enabled: bool


@router.get("/lookup")
def lookup_indicator(
    indicator: str = Query(..., min_length=1, max_length=512),
    indicator_type: str = Query("ip"),
    bypass_cache: bool = Query(False),
    user: AuthenticatedUser = Depends(require_permission("incidents:view")),
) -> Dict[str, Any]:
    try:
        return intel_service.lookup(
            indicator, indicator_type=indicator_type, bypass_cache=bypass_cache, scope=user.tenant_id
        ).model_dump()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/health")
def intelligence_health(
    _: AuthenticatedUser = Depends(require_permission("incidents:view")),
) -> Dict[str, Any]:
    return intel_service.health()


@router.post("/cache/invalidate")
def invalidate_intel_cache(
    indicator: str = Query(..., min_length=1, max_length=512),
    indicator_type: str = Query("ip"),
    user: AuthenticatedUser = Depends(require_permission("intelligence:manage")),
) -> Dict[str, Any]:
    norm_type = indicator_type.strip().lower()
    if norm_type not in VALID_INDICATOR_TYPES:
        raise HTTPException(status_code=400, detail=f"Unsupported indicator_type '{indicator_type}'")
    removed = intel_service.cache.invalidate(indicator, norm_type, scope=user.tenant_id)
    return {
        "invalidated": removed,
        "indicator": indicator.strip(),
        "indicator_type": norm_type,
        "tenant_id": user.tenant_id,
    }


@router.get("/rules")
def list_detection_rules(
    _: AuthenticatedUser = Depends(require_permission("incidents:view")),
) -> List[Dict[str, Any]]:
    return detection_engine.list_rules()


@router.post("/rules/{rule_id}/toggle")
def toggle_detection_rule(
    rule_id: str,
    req: ToggleRuleRequest,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_permission("intelligence:manage")),
) -> Dict[str, Any]:
    ok = detection_engine.set_rule_enabled(rule_id, req.enabled, actor=user.username)
    if not ok:
        raise HTTPException(status_code=404, detail=f"Detection rule {rule_id} not found")
    audit_service.record_event(
        db=db,
        tenant_id=user.tenant_id,
        actor_id=user.user_id,
        actor_username=user.username,
        action="DETECTION_RULE_TOGGLED",
        resource_type="detection_rule",
        resource_id=rule_id,
        after_state={"enabled": req.enabled},
    )
    return {"rule_id": rule_id, "enabled": req.enabled, "audit_log_size": len(detection_engine.get_rule_audit_log())}


@router.get("/metrics")
def detection_metrics(
    _: AuthenticatedUser = Depends(require_permission("incidents:view")),
) -> Dict[str, Any]:
    return {
        "detection": detection_engine.get_metrics(),
        "intelligence": intel_service.health(),
    }


@router.get("/mitre-coverage")
def mitre_coverage_matrix(
    _: AuthenticatedUser = Depends(require_permission("incidents:view")),
) -> List[Dict[str, object]]:
    return get_mitre_coverage_matrix()
