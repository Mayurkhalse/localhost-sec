"""
AI Defense Recommendation Engine.
Translates validated AI recommendations into Domain A DefensiveActionProposal vectors
and submits them strictly through DefenseStateMachine (DDPS Ω1–Ω5 + Human Approval).
"""

import uuid
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from backend.app.aegis.defense_state_machine import DefenseStateMachine, defense_state_machine
from backend.app.ai_security.schemas import RecommendationSubmissionResult
from backend.app.schemas.models import DefensiveActionProposal
from backend.db.models import AIRecommendation

ACTION_HEAD_ORDER = [
    "edge_rate_limit_level",
    "connection_limit_level",
    "app_quota_level",
    "auth_throttle_level",
    "app_concurrency_level",
    "segmentation_mode",
    "egress_limit_level",
    "workload_priority_level",
]


def build_action_vector_from_recommendations(
    recs: List[AIRecommendation],
    base_policy: Optional[Dict[str, int]] = None,
) -> List[int]:
    policy = {k: int((base_policy or {}).get(k, 0)) for k in ACTION_HEAD_ORDER}
    for rec in recs:
        if rec.action_type in policy:
            policy[rec.action_type] = max(0, min(2, int(rec.target_level)))
    return [policy[k] for k in ACTION_HEAD_ORDER]


def submit_recommendation_to_defense_pipeline(
    db: Session,
    recommendation_id: str,
    current_state: Optional[Dict[str, Any]] = None,
    state_machine: Optional[DefenseStateMachine] = None,
) -> RecommendationSubmissionResult:
    """
    Submits a persisted AIRecommendation to DefenseStateMachine -> DDPS Ω1–Ω5 -> Human Approval.
    AI never executes or bypasses DDPS.
    """
    rec_uuid = uuid.UUID(recommendation_id)
    rec = db.query(AIRecommendation).filter_by(recommendation_id=rec_uuid).first()
    if not rec:
        raise KeyError(f"AIRecommendation {recommendation_id} not found")

    sm = state_machine or defense_state_machine
    vec = build_action_vector_from_recommendations([rec])
    proposal = DefensiveActionProposal.from_list(vec)

    # Force human approval if AI flagged requires_approval or high impact
    result = sm.propose_defense(
        db=db,
        proposed_action=proposal,
        incident_id=str(rec.incident_id),
        current_state=current_state or {},
        require_human_approval=True if rec.requires_approval else None,
    )

    rec.approval_id = uuid.UUID(result["approval_id"])
    rec.execution_id = uuid.UUID(result["execution_id"])
    rec.status = result["defense_state"]
    db.commit()

    return RecommendationSubmissionResult(
        recommendation_id=str(rec.recommendation_id),
        action_vector=vec,
        execution_id=result["execution_id"],
        approval_id=result["approval_id"],
        defense_state=result["defense_state"],
        approval_status=result["approval_status"],
        ddps_approved=result["ddps_approved"],
        rejected_reasons=result.get("rejected_reasons", []),
    )
