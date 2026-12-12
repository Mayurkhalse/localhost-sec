"""
Database Persistence & Audit Service for Domain C AI Reasoning.
Persists AIReasoningSession, AIReasoningResult, AIRecommendation, and AIReasoningFeedback
without ever storing API keys or sensitive credentials.
"""

import uuid
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from backend.app.ai_security.context_builder import ScopedSecurityContext
from backend.app.ai_security.schemas import AIReasoningResponse
from backend.db.models import (
    AIReasoningFeedback,
    AIReasoningResult,
    AIReasoningSession,
    AIRecommendation,
)


def persist_reasoning_session(
    db: Session,
    context: ScopedSecurityContext,
    response: AIReasoningResponse,
    requested_by_user_id: Optional[str] = None,
    error_message: Optional[str] = None,
) -> AIReasoningResponse:
    reasoning_uuid = uuid.uuid4()
    inc_uuid = uuid.UUID(context.incident_id)
    user_uuid = uuid.UUID(requested_by_user_id) if requested_by_user_id else None

    session_row = AIReasoningSession(
        reasoning_id=reasoning_uuid,
        incident_id=inc_uuid,
        requested_by=user_uuid,
        provider=response.model_metadata.provider,
        model_id=response.model_metadata.model,
        prompt_version=response.model_metadata.prompt_version,
        origin=response.model_metadata.origin.value,
        operating_state=response.model_metadata.operating_state.value,
        validation_status=response.validation_status,
        context_evidence_ids=sorted(context.valid_evidence_ids),
        latency_ms=response.model_metadata.latency_ms,
        token_usage=response.model_metadata.token_usage,
        error_message=error_message,
    )
    db.add(session_row)
    db.flush()

    response.reasoning_id = str(reasoning_uuid)
    db.add(
        AIReasoningResult(
            result_id=uuid.uuid4(),
            reasoning_id=reasoning_uuid,
            incident_id=inc_uuid,
            severity=response.threat_assessment.severity,
            confidence=response.threat_assessment.confidence,
            calibrated_confidence=response.threat_assessment.calibrated_confidence,
            structured_output=response.model_dump(),
        )
    )

    for rec in response.recommended_actions:
        db.add(
            AIRecommendation(
                recommendation_id=uuid.uuid4(),
                reasoning_id=reasoning_uuid,
                incident_id=inc_uuid,
                action_type=rec.action_type,
                target_level=rec.target_level,
                risk=rec.risk,
                rationale=rec.rationale,
                requires_approval=rec.requires_approval,
                status="PROPOSED",
            )
        )

    db.commit()
    return response


def get_reasoning_by_id(db: Session, reasoning_id: str) -> Optional[Dict[str, Any]]:
    rid = uuid.UUID(reasoning_id)
    res = db.query(AIReasoningResult).filter_by(reasoning_id=rid).first()
    if not res:
        return None
    recs = db.query(AIRecommendation).filter_by(reasoning_id=rid).all()
    payload = dict(res.structured_output)
    payload["persisted_recommendations"] = [
        {
            "recommendation_id": str(r.recommendation_id),
            "action_type": r.action_type,
            "target_level": r.target_level,
            "risk": r.risk,
            "requires_approval": r.requires_approval,
            "status": r.status,
            "approval_id": str(r.approval_id) if r.approval_id else None,
            "execution_id": str(r.execution_id) if r.execution_id else None,
        }
        for r in recs
    ]
    return payload


def list_incident_analyses(db: Session, incident_id: str) -> List[Dict[str, Any]]:
    inc_uuid = uuid.UUID(incident_id)
    rows = (
        db.query(AIReasoningSession)
        .filter_by(incident_id=inc_uuid)
        .order_by(AIReasoningSession.created_at.desc())
        .limit(20)
        .all()
    )
    out: List[Dict[str, Any]] = []
    for s in rows:
        item = get_reasoning_by_id(db, str(s.reasoning_id))
        if item:
            out.append(item)
    return out


def record_feedback(
    db: Session,
    reasoning_id: str,
    helpful: bool,
    accurate: bool,
    notes: Optional[str] = None,
    submitted_by_user_id: Optional[str] = None,
) -> Dict[str, Any]:
    rid = uuid.UUID(reasoning_id)
    if not db.query(AIReasoningSession).filter_by(reasoning_id=rid).first():
        raise KeyError(f"Reasoning session {reasoning_id} not found")
    fb = AIReasoningFeedback(
        feedback_id=uuid.uuid4(),
        reasoning_id=rid,
        submitted_by=uuid.UUID(submitted_by_user_id) if submitted_by_user_id else None,
        helpful=helpful,
        accurate=accurate,
        notes=notes,
    )
    db.add(fb)
    db.commit()
    return {
        "feedback_id": str(fb.feedback_id),
        "reasoning_id": reasoning_id,
        "helpful": helpful,
        "accurate": accurate,
    }
