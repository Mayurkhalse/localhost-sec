"""Unit tests for Domain C evidence grounding and hallucination control."""

import pytest

from backend.app.ai_security.context_builder import ContextEvidenceRef, ScopedSecurityContext
from backend.app.ai_security.evidence_validator import validate_evidence_grounding
from backend.app.ai_security.exceptions import EvidenceValidationError
from backend.app.ai_security.response_parser import parse_model_response


def _sample_context() -> ScopedSecurityContext:
    return ScopedSecurityContext(
        incident_id="inc-ev-1",
        source_id="rng-1",
        target_service="auth_service",
        incident_status="OPEN",
        deterministic_severity="HIGH",
        observed_techniques=["T1110"],
        evidence_items=[
            ContextEvidenceRef(
                evidence_id="real-ev-1",
                evidence_type="detection",
                source="AEGIS-RULE-T1110",
                timestamp="2026-12-12T00:00:00+00:00",
                summary="Brute force burst",
            )
        ],
        valid_evidence_ids={"real-ev-1"},
    )


def test_evidence_validator_accepts_valid_and_flags_fabricated_claims():
    ctx = _sample_context()
    fabricated_raw = """{
      "summary": "Policy was already executed automatically by AI.",
      "threat_assessment": {"severity": "HIGH", "confidence": 0.9, "reasoning": "Fake execution claim"},
      "attack_analysis": {"techniques": ["T1110", "T9999"], "attack_stage": "Initial Access", "observed_behaviors": ["login"]},
      "evidence": [
        {"evidence_id": "real-ev-1", "source": "AEGIS", "observation": "valid", "supports": "T1110"},
        {"evidence_id": "fake-ev-999", "source": "AEGIS", "observation": "hallucinated", "supports": "T9999"}
      ],
      "uncertainties": [],
      "recommended_actions": [],
      "additional_data_required": []
    }"""
    parsed = parse_model_response(fabricated_raw, "inc-ev-1", "gemini", "gemma-3-27b-it", 5.0, {})

    validated, warnings = validate_evidence_grounding(parsed, ctx, strict=False)
    assert validated.validation_status == "UNVERIFIED_EVIDENCE"
    assert len(warnings) == 3
    assert validated.evidence[0].verified is True
    assert validated.evidence[1].verified is False

    with pytest.raises(EvidenceValidationError):
        validate_evidence_grounding(parsed, ctx, strict=True)
