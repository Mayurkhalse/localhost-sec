"""
Evidence Validation and Hallucination Control for Domain C.
Ensures factual claims reference real scoped evidence IDs, techniques match observations,
and AI never falsely claims a recommended defense was already executed.
"""

import re
from typing import List, Tuple

from backend.app.ai_security.context_builder import ScopedSecurityContext
from backend.app.ai_security.exceptions import EvidenceValidationError
from backend.app.ai_security.schemas import AIReasoningResponse

_FALSE_EXEC_RE = re.compile(
    r"\b(already executed|was enforced automatically|policy has been applied by ai|ddps bypassed)\b",
    re.IGNORECASE,
)


def validate_evidence_grounding(
    response: AIReasoningResponse,
    context: ScopedSecurityContext,
    strict: bool = False,
) -> Tuple[AIReasoningResponse, List[str]]:
    """
    Validates every evidence item and technique claim against `context`.
    Returns (validated_response, list_of_warnings).
    In strict mode, raises EvidenceValidationError if any fabricated evidence or technique is detected.
    """
    warnings: List[str] = []

    # 1. Verify every cited evidence_id exists in scoped context
    for item in response.evidence:
        if item.evidence_id not in context.valid_evidence_ids:
            item.verified = False
            warnings.append(f"Fabricated or out-of-scope evidence_id: {item.evidence_id}")

    # 2. Verify techniques are grounded in observed_techniques
    observed_set = set(context.observed_techniques)
    for tech in response.attack_analysis.techniques:
        if tech not in observed_set:
            warnings.append(f"Unobserved MITRE technique claimed: {tech}")

    # 3. Verify AI does not claim a recommended action was executed when no VERIFIED execution exists
    has_verified_exec = any(d.get("state") == "VERIFIED" for d in context.defense_history)
    if not has_verified_exec and _FALSE_EXEC_RE.search(response.summary + " " + response.threat_assessment.reasoning):
        warnings.append("Model falsely claimed defense execution without a VERIFIED execution record")

    if warnings:
        if strict:
            raise EvidenceValidationError("; ".join(warnings))
        response.validation_status = "UNVERIFIED_EVIDENCE"
        response.uncertainties = list(dict.fromkeys([*response.uncertainties, *warnings]))
    else:
        response.validation_status = "VERIFIED"

    return response, warnings
