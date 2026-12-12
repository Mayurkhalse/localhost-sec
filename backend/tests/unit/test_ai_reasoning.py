"""Unit tests for Domain C schemas, parser, threat assessment, and evaluation suite."""

import pytest

from backend.app.ai_security.config import AISecurityConfig
from backend.app.ai_security.context_builder import ContextEvidenceRef, ScopedSecurityContext
from backend.app.ai_security.evaluation import build_contract_eval_provider, run_domain_c_evaluation
from backend.app.ai_security.exceptions import MalformedModelOutputError
from backend.app.ai_security.response_parser import parse_model_response
from backend.app.ai_security.threat_assessment import apply_threat_assessment


def test_parse_model_response_rejects_malformed_json():
    for bad in [
        "",
        "not json at all",
        '{"summary": "truncated',
        '["list", "root"]',
        '{"summary": "missing required fields"}',
        '{"summary": "bad sev", "threat_assessment": {"severity": "EXTREME", "confidence": 0.5, "reasoning": "x"}, "attack_analysis": {"techniques": [], "attack_stage": "x", "observed_behaviors": []}}',
        '{"summary": "bad conf", "threat_assessment": {"severity": "HIGH", "confidence": 1.5, "reasoning": "x"}, "attack_analysis": {"techniques": [], "attack_stage": "x", "observed_behaviors": []}}',
        '{"summary": "bad action", "threat_assessment": {"severity": "HIGH", "confidence": 0.8, "reasoning": "x"}, "attack_analysis": {"techniques": [], "attack_stage": "x", "observed_behaviors": []}, "recommended_actions": [{"action_type": "rm_rf_root", "target_level": 2, "rationale": "x", "expected_effect": "x", "risk": "HIGH"}]}',
    ]:
        with pytest.raises(MalformedModelOutputError):
            parse_model_response(bad, "inc-1", "gemini", "gemma-3-27b-it", 10.0, {})

    # Markdown-wrapped valid JSON succeeds
    fenced = """```json
    {
      "summary": "Markdown wrapped",
      "threat_assessment": {"severity": "HIGH", "confidence": 0.85, "reasoning": "ok"},
      "attack_analysis": {"techniques": ["T1110"], "attack_stage": "Initial Access", "observed_behaviors": ["burst"]}
    }
    ```"""
    parsed = parse_model_response(fenced, "inc-1", "gemini", "gemma-3-27b-it", 10.0, {})
    assert parsed.summary == "Markdown wrapped"


def test_threat_assessment_preserves_authoritative_aegis_severity():
    ctx = ScopedSecurityContext(
        incident_id="inc-1",
        source_id="rng-1",
        target_service="app_api",
        incident_status="OPEN",
        deterministic_severity="CRITICAL",
        observed_techniques=["T1190"],
        evidence_items=[
            ContextEvidenceRef(
                evidence_id="ev-1",
                evidence_type="detection",
                source="AEGIS",
                timestamp="2026-12-12T00:00:00+00:00",
                summary="T1190 exploit",
            )
        ],
        valid_evidence_ids={"ev-1"},
    )
    raw = """{
      "summary": "Low risk",
      "threat_assessment": {"severity": "LOW", "confidence": 0.9, "reasoning": "Understated"},
      "attack_analysis": {"techniques": ["T1190"], "attack_stage": "Exploitation", "observed_behaviors": ["probe"]},
      "evidence": [{"evidence_id": "ev-1", "source": "AEGIS", "observation": "probe", "supports": "T1190"}],
      "uncertainties": [],
      "recommended_actions": [],
      "additional_data_required": []
    }"""
    parsed = parse_model_response(raw, "inc-1", "gemini", "gemma-3-27b-it", 12.0, {})
    assessed = apply_threat_assessment(parsed, ctx, unverified_warnings=0)
    assert assessed.threat_assessment.severity == "CRITICAL"
    assert any("overridden by authoritative AEGIS severity" in u for u in assessed.uncertainties)
    assert 0.05 <= assessed.threat_assessment.calibrated_confidence <= 0.99


def test_domain_c_reproducible_evaluation_suite():
    provider = build_contract_eval_provider()
    cfg = AISecurityConfig(
        enabled=True, provider="gemini", model="gemma-3-27b-it", api_key="eval-contract-key", max_retries=0
    )
    summary = run_domain_c_evaluation(provider, cfg)
    assert summary.total_cases == 12
    assert summary.schema_valid_rate == 1.0
    assert summary.evidence_validity_rate == 1.0
    assert summary.ddps_compatibility_rate == 1.0
    assert summary.unsupported_claim_rate == 0.0


def test_parse_model_response_unwraps_single_element_json_array():
    import json
    from backend.app.ai_security.response_parser import parse_model_response

    payload = [
        {
            "incident_id": "inc-arr",
            "summary": "Wrapped in array",
            "threat_assessment": {"severity": "HIGH", "confidence": 0.8, "reasoning": "Valid"},
            "attack_analysis": {"techniques": ["T1190"], "attack_stage": "Exploit", "observed_behaviors": ["Probe"]},
            "evidence": [],
            "uncertainties": [],
            "recommended_actions": [],
            "additional_data_required": [],
        }
    ]
    parsed = parse_model_response(
        raw_text=json.dumps(payload),
        incident_id="inc-arr",
        provider="gemini",
        model="gemma-4-26b-a4b-it",
        latency_ms=120.0,
        token_usage={},
    )
    assert parsed.incident_id == "inc-arr"
    assert parsed.summary == "Wrapped in array"
