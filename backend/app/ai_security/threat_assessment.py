"""
Threat Assessment Engine for Domain C.
Ensures authoritative deterministic AEGIS severity is preserved when AI severity conflicts.
"""

from backend.app.ai_security.confidence import calibrate_confidence
from backend.app.ai_security.context_builder import ScopedSecurityContext
from backend.app.ai_security.schemas import AIReasoningResponse

_SEV_RANK = {"LOW": 1, "MEDIUM": 2, "HIGH": 3, "CRITICAL": 4}


def apply_threat_assessment(
    response: AIReasoningResponse,
    context: ScopedSecurityContext,
    unverified_warnings: int,
) -> AIReasoningResponse:
    det_sev = context.deterministic_severity.upper()
    if det_sev not in _SEV_RANK:
        det_sev = "MEDIUM"
    ai_sev = response.threat_assessment.severity.upper()

    # Authoritative deterministic rule: AI may escalate or explain, never silently downgrade AEGIS severity
    if _SEV_RANK.get(ai_sev, 0) < _SEV_RANK[det_sev]:
        response.uncertainties = list(
            dict.fromkeys(
                [
                    *response.uncertainties,
                    f"AI suggested severity {ai_sev} overridden by authoritative AEGIS severity {det_sev}",
                ]
            )
        )
        response.threat_assessment.severity = det_sev  # type: ignore[assignment]

    verified_count = sum(1 for e in response.evidence if e.verified)
    response.threat_assessment.calibrated_confidence = calibrate_confidence(
        response.threat_assessment.confidence,
        context=context,
        verified_evidence_count=verified_count,
        unverified_warnings=unverified_warnings,
    )
    return response
