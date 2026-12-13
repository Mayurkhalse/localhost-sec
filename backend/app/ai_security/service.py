"""
Top-level Domain C AI Security Service with Dependency Injection & Persistence.
"""

from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from backend.app.ai_security.audit import (
    get_reasoning_by_id,
    list_incident_analyses,
    persist_reasoning_session,
    record_feedback,
)
from backend.app.ai_security.config import AISecurityConfig
from backend.app.ai_security.context_builder import SecurityContextBuilder
from backend.app.ai_security.defense_recommender import submit_recommendation_to_defense_pipeline
from backend.app.ai_security.gemma_provider import build_provider
from backend.app.ai_security.provider import AIModelProvider
from backend.app.ai_security.reasoning_engine import AISecurityReasoningEngine
from backend.app.ai_security.schemas import (
    AIReasoningResponse,
    ProviderHealthStatus,
    RecommendationSubmissionResult,
)
from backend.app.telemetry.redis_broker import broker


class AISecurityService:
    """Facade coordinating context building, AI reasoning, DB persistence, and defense submission."""

    def __init__(
        self,
        provider: Optional[AIModelProvider] = None,
        config: Optional[AISecurityConfig] = None,
        context_builder: Optional[SecurityContextBuilder] = None,
    ) -> None:
        self.config = config or AISecurityConfig.from_env()
        self.provider = provider or build_provider(config=self.config)
        self.context_builder = context_builder or SecurityContextBuilder()
        self.engine = AISecurityReasoningEngine(provider=self.provider, config=self.config)

    def analyze_incident(
        self,
        db: Session,
        incident_id: str,
        requested_by_user_id: Optional[str] = None,
        strict_evidence: bool = False,
    ) -> AIReasoningResponse:
        context = self.context_builder.build_for_incident(db, incident_id)
        response, err_msg = self.engine.reason(context, strict_evidence=strict_evidence)
        persisted = persist_reasoning_session(
            db=db,
            context=context,
            response=response,
            requested_by_user_id=requested_by_user_id,
            error_message=err_msg,
        )
        broker.publish_event(
            "aegis.ai_reasoning",
            {
                "event_type": "ai.reasoning.completed",
                "incident_id": incident_id,
                "reasoning_id": persisted.reasoning_id,
                "origin": persisted.model_metadata.origin.value,
                "severity": persisted.threat_assessment.severity,
            },
        )
        return persisted

    def get_reasoning(self, db: Session, reasoning_id: str) -> Optional[Dict[str, Any]]:
        return get_reasoning_by_id(db, reasoning_id)

    def get_incident_analyses(self, db: Session, incident_id: str) -> List[Dict[str, Any]]:
        return list_incident_analyses(db, incident_id)

    def submit_recommendation(
        self,
        db: Session,
        recommendation_id: str,
        current_state: Optional[Dict[str, Any]] = None,
    ) -> RecommendationSubmissionResult:
        return submit_recommendation_to_defense_pipeline(
            db=db,
            recommendation_id=recommendation_id,
            current_state=current_state,
        )

    def submit_feedback(
        self,
        db: Session,
        reasoning_id: str,
        helpful: bool,
        accurate: bool,
        notes: Optional[str] = None,
        submitted_by_user_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        return record_feedback(
            db=db,
            reasoning_id=reasoning_id,
            helpful=helpful,
            accurate=accurate,
            notes=notes,
            submitted_by_user_id=submitted_by_user_id,
        )

    def get_provider_health(self) -> ProviderHealthStatus:
        return self.provider.health_check()

    def get_status(self) -> Dict[str, Any]:
        health = self.get_provider_health()
        return {
            "config": self.config.safe_public_dict(),
            "health": health.model_dump(),
        }


ai_security_service = AISecurityService()
