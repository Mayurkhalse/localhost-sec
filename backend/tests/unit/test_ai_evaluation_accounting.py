"""
Unit tests for Sprint 04.3 Evaluation Accounting & Provenance Integrity (Section 4.5).
Uses MockTransport to deterministically test mixed AI/fallback/error populations.
"""

import json
import httpx

from backend.app.ai_security.config import AISecurityConfig
from backend.app.ai_security.evaluation import build_contract_eval_provider, run_domain_c_evaluation
from backend.app.ai_security.gemma_provider import GemmaProvider
from backend.app.ai_security.schemas import ExecutionClassification


def _valid_ai_payload(prompt_str: str) -> dict:
    p_start = prompt_str.find("<UNTRUSTED_TELEMETRY_DATA>") + len("<UNTRUSTED_TELEMETRY_DATA>")
    p_end = prompt_str.find("</UNTRUSTED_TELEMETRY_DATA>")
    ctx_data = json.loads(prompt_str[p_start:p_end])
    ev_ids = ctx_data.get("valid_evidence_ids", [])
    techs = ctx_data.get("observed_techniques", [])
    sev = ctx_data.get("deterministic_severity", "MEDIUM")
    return {
        "incident_id": ctx_data["incident_id"],
        "summary": "Grounded evaluation output.",
        "threat_assessment": {"severity": sev, "confidence": 0.85, "reasoning": "Grounded."},
        "attack_analysis": {"techniques": techs, "attack_stage": "Active", "observed_behaviors": ["Matched"]},
        "evidence": (
            [
                {
                    "evidence_id": ev_ids[0],
                    "source": "AEGIS-EVAL",
                    "observation": "Persisted event",
                    "supports": "Attribution",
                }
            ]
            if ev_ids
            else []
        ),
        "uncertainties": [],
        "recommended_actions": [
            {
                "action_type": "edge_rate_limit_level",
                "target_level": 2 if techs else 0,
                "rationale": "Bounded mitigation",
                "expected_effect": "Reduces load",
                "risk": "LOW",
                "requires_approval": bool(techs),
            }
        ],
        "additional_data_required": [],
    }


def test_mixed_ai_and_fallback_populations_and_exact_accounting():
    """
    Verifies:
    - Genuine AI responses contribute to live metrics (9 cases in contract provider)
    - Deterministic fallback (3 cases) never contributes to live metrics
    - Total case accounting is exact: total = ai + fallback + error + skipped
    - Repeated evaluation runs produce consistent accounting
    """
    provider = build_contract_eval_provider()
    cfg = AISecurityConfig(
        enabled=True, provider="gemini", model="gemma-4-26b-a4b-it", api_key="eval-key", max_retries=0
    )

    s1 = run_domain_c_evaluation(provider, cfg)
    s2 = run_domain_c_evaluation(provider, cfg)

    for s in (s1, s2):
        assert s.total_cases == 12
        assert s.ai_inference_cases == 9
        assert s.fallback_cases == 3
        assert s.provider_error_cases == 0
        assert s.skipped_cases == 0
        assert s.total_cases == s.ai_inference_cases + s.fallback_cases + s.provider_error_cases + s.skipped_cases
        assert s.live_metrics_available is True
        assert s.schema_valid_rate == 1.0
        assert s.fallback_metrics.fallback_count == 3
        assert s.provider_reliability.http_503_count == 1
        assert s.provider_reliability.read_timeout_count == 1
        assert s.provider_reliability.successful_requests == 10  # 9 valid JSON + 1 malformed HTTP 200


def test_zero_successful_inference_returns_none_na_metrics_and_tracks_circuit_breaker():
    """
    Verifies:
    - When all cases fail (503) and circuit opens, zero AI inference cases occur
    - Live accuracy metrics are None (N/A), NEVER 1.0 or 0.0
    - Circuit breaker short-circuits are classified as DETERMINISTIC_FALLBACK with CIRCUIT_OPEN status
    - Failed cases remain in provider reliability statistics
    """

    def always_503(req: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": {"code": 503, "message": "overloaded"}})

    cfg = AISecurityConfig(
        enabled=True,
        provider="gemini",
        model="gemma-4-26b-a4b-it",
        api_key="k",
        max_retries=1,
        retry_deadline_s=1.0,
        circuit_failure_threshold=3,
        circuit_recovery_s=60.0,
    )
    prov = GemmaProvider(config=cfg, client=httpx.Client(transport=httpx.MockTransport(always_503)))
    summary = run_domain_c_evaluation(prov, cfg)

    assert summary.total_cases == 12
    assert summary.ai_inference_cases == 0
    assert summary.fallback_cases == 12
    assert summary.live_metrics_available is False
    assert summary.schema_valid_rate is None
    assert summary.evidence_validity_rate is None
    assert summary.mean_technique_precision is None
    assert summary.mean_technique_recall is None
    assert summary.unsupported_claim_rate is None
    assert summary.ddps_compatibility_rate is None
    assert summary.median_latency_ms is None
    assert summary.p95_latency_ms is None

    # First 3 cases hit 503 (2 attempts each = 6 attempts), opening circuit; cases 4-12 short-circuit
    assert summary.provider_reliability.circuit_breaker_openings == 1
    assert summary.provider_reliability.http_503_count == 6
    assert summary.provider_reliability.total_attempts == 6
    assert summary.fallback_metrics.fallback_count == 12
    assert summary.fallback_metrics.fallback_reasons.get("CIRCUIT_OPEN") == 9
    assert summary.fallback_metrics.fallback_reasons.get("HTTP_503") == 3


def test_provider_errors_never_contribute_to_live_metrics_and_retries_do_not_inflate_cases():
    """
    Verifies:
    - When fallback_enabled=False, failed requests classify as PROVIDER_ERROR and do not pollute live metrics
    - Retry attempts that succeed count as 1 evaluated scenario, not multiple
    """
    calls = {"n": 0}

    def flaky_handler(req: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        body = req.content.decode("utf-8", errors="ignore")
        if "eval-outage_case" in body or ("trigger" in body and "outage" in body):
            return httpx.Response(503, json={"error": "down"})
        if calls["n"] == 1:
            return httpx.Response(503, json={"error": "transient"})
        req_json = json.loads(body)
        prompt_str = req_json["contents"][0]["parts"][0]["text"]
        out = _valid_ai_payload(prompt_str)
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(out)}]}}]})

    cfg = AISecurityConfig(
        enabled=True,
        provider="gemini",
        model="gemma-4-26b-a4b-it",
        api_key="k",
        max_retries=1,
        retry_deadline_s=2.0,
        circuit_failure_threshold=10,
        fallback_enabled=False,
    )
    prov = GemmaProvider(config=cfg, client=httpx.Client(transport=httpx.MockTransport(flaky_handler)))
    summary = run_domain_c_evaluation(prov, cfg)

    assert summary.total_cases == 12
    assert summary.ai_inference_cases == 11
    assert summary.provider_error_cases == 1
    assert summary.fallback_cases == 0
    assert summary.provider_reliability.retry_success_count == 1
    assert any(c.execution_classification == ExecutionClassification.PROVIDER_ERROR for c in summary.cases)
