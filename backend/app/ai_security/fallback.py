"""
Deterministic Fallback Engine for Domain C Offline / Degraded / Disabled Modes.
Provides factual AEGIS + MITRE + DDPS explanations WITHOUT fabricating AI reasoning.
"""

from typing import List

from backend.app.ai_security.context_builder import ScopedSecurityContext
from backend.app.ai_security.mitre_context import get_mitre_context
from backend.app.ai_security.schemas import (
    AIReasoningResponse,
    AttackAnalysisOutput,
    EvidenceItem,
    ModelMetadataOutput,
    OperatingState,
    RecommendedActionOutput,
    ResponseOrigin,
    ThreatAssessmentOutput,
)


def build_deterministic_fallback(
    context: ScopedSecurityContext,
    operating_state: OperatingState,
    provider_name: str,
    model_name: str,
    reason: str,
) -> AIReasoningResponse:
    mitre_info = get_mitre_context(context.observed_techniques)
    evidence_items: List[EvidenceItem] = [
        EvidenceItem(
            evidence_id=ev.evidence_id,
            source=ev.source,
            observation=ev.summary,
            supports=f"Observed {ev.evidence_type} for incident {context.incident_id}",
            verified=True,
        )
        for ev in context.evidence_items[:5]
    ]

    recs: List[RecommendedActionOutput] = []
    additional_data: List[str] = []
    stages: List[str] = []

    for tech_id in context.observed_techniques:
        info = mitre_info.get(tech_id)
        if not info:
            continue
        stages.append(str(info.get("attack_stage", "Unknown")))
        for item in info.get("additional_evidence_needed", []):  # type: ignore[attr-defined]
            additional_data.append(str(item))
        for ctrl_name, lvl in info.get("recommended_controls", []):  # type: ignore[attr-defined]
            recs.append(
                RecommendedActionOutput(
                    action_type=ctrl_name,  # type: ignore[arg-type]
                    target_level=int(lvl),
                    rationale=f"Deterministic MITRE {tech_id} mitigation rule for {context.target_service}",
                    expected_effect=f"Set {ctrl_name} to level {lvl} subject to DDPS Ω1-Ω5",
                    risk="MEDIUM" if int(lvl) == 2 else "LOW",
                    requires_approval=int(lvl) >= 2,
                )
            )

    sev = context.deterministic_severity.upper()
    if sev not in ("LOW", "MEDIUM", "HIGH", "CRITICAL"):
        sev = "MEDIUM"

    return AIReasoningResponse(
        incident_id=context.incident_id,
        summary=(
            f"[Deterministic Fallback — AI {operating_state.value}: {reason}] "
            f"AEGIS observed {', '.join(context.observed_techniques)} targeting {context.target_service}."
        ),
        threat_assessment=ThreatAssessmentOutput(
            severity=sev,  # type: ignore[arg-type]
            confidence=0.0,
            calibrated_confidence=0.65 if evidence_items else 0.35,
            reasoning=f"Rule-based fallback using {len(evidence_items)} persisted AEGIS evidence records ({reason}).",
        ),
        attack_analysis=AttackAnalysisOutput(
            techniques=context.observed_techniques,
            attack_stage=", ".join(dict.fromkeys(stages)) or "Under Investigation",
            observed_behaviors=[ev.summary for ev in context.evidence_items[:5]],
        ),
        evidence=evidence_items,
        uncertainties=[f"AI provider unavailable ({operating_state.value}): {reason}"],
        recommended_actions=recs[:4],
        additional_data_required=list(dict.fromkeys(additional_data))[:5],
        validation_status="FALLBACK",
        model_metadata=ModelMetadataOutput(
            provider=provider_name,
            model=model_name,
            origin=ResponseOrigin.DETERMINISTIC_FALLBACK,
            operating_state=operating_state,
            latency_ms=0.0,
        ),
    )
