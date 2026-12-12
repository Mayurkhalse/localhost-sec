"""Unit & contract tests for GemmaProvider (Gemini, Ollama, OpenAI-compat, timeouts, secret redaction)."""

import json
import os
import httpx
import pytest

from backend.app.ai_security.config import AISecurityConfig
from backend.app.ai_security.exceptions import ProviderTimeoutError, ProviderUnavailableError
from backend.app.ai_security.gemma_provider import GemmaProvider
from backend.app.ai_security.schemas import OperatingState


def test_gemma_provider_gemini_and_local_contracts():
    secret = "SUPER_SECRET_KEY_12345"

    def gemini_handler(req: httpx.Request) -> httpx.Response:
        assert secret not in str(req.url)
        assert req.headers.get("x-goog-api-key") == secret
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": '{"ok": true}'}]}}],
                "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 5},
            },
        )

    cfg = AISecurityConfig(enabled=True, provider="gemini", model="gemma-3-27b-it", api_key=secret, max_retries=0)
    prov = GemmaProvider(config=cfg, client=httpx.Client(transport=httpx.MockTransport(gemini_handler)))
    res = prov.generate("sys", "usr")
    assert json.loads(res.raw_text) == {"ok": True}
    assert res.token_usage["output_tokens"] == 5

    # Local Gemma (Ollama) contract
    def local_handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"response": '{"ok": "local"}', "prompt_eval_count": 8, "eval_count": 4})

    cfg_local = AISecurityConfig(
        enabled=True, provider="gemma_local", model="gemma3:4b", base_url="http://127.0.0.1:11434", max_retries=0
    )
    prov_local = GemmaProvider(config=cfg_local, client=httpx.Client(transport=httpx.MockTransport(local_handler)))
    res_local = prov_local.generate("sys", "usr")
    assert json.loads(res_local.raw_text) == {"ok": "local"}


def test_gemma_provider_redacts_secrets_on_timeout_and_error():
    secret = "AIzaSySecretKeyNeverLeak999"

    def timeout_handler(req: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout(f"timeout calling {req.url}")

    cfg = AISecurityConfig(enabled=True, provider="gemini", model="gemma-3-27b-it", api_key=secret, max_retries=1)
    prov = GemmaProvider(config=cfg, client=httpx.Client(transport=httpx.MockTransport(timeout_handler)))
    with pytest.raises(ProviderTimeoutError) as exc_info:
        prov.generate("sys", "usr")
    assert secret not in str(exc_info.value)


def test_gemma_provider_offline_when_unconfigured():
    cfg = AISecurityConfig(enabled=True, provider="gemini", model="gemma-3-27b-it", api_key="")
    prov = GemmaProvider(config=cfg)
    health = prov.health_check()
    assert health.operating_state == OperatingState.OFFLINE
    with pytest.raises(ProviderUnavailableError):
        prov.generate("sys", "usr")


@pytest.mark.live_provider
def test_live_gemma_provider_inference_when_configured():
    cfg = AISecurityConfig.from_env()
    if not cfg.has_credentials() or (cfg.provider == "gemma_local" and not os.getenv("BASTIONX_AI_LIVE_TEST")):
        pytest.skip("BLOCKED: live provider credentials/server not configured in environment")
    prov = GemmaProvider(config=cfg)
    try:
        res = prov.generate(
            'Respond with valid JSON only: {"status": "ok"}', 'Return {"status": "ok"}.', max_output_tokens=512
        )
        assert res.raw_text.strip() != ""
        parsed = json.loads(res.raw_text) if res.raw_text.strip().startswith("{") else None
        assert parsed is not None or "ok" in res.raw_text.lower()
    finally:
        prov.close()


def test_gemma_provider_http_429_500_and_recovery():
    from backend.app.ai_security.context_builder import ContextEvidenceRef, ScopedSecurityContext
    from backend.app.ai_security.reasoning_engine import AISecurityReasoningEngine
    from backend.app.ai_security.schemas import ResponseOrigin

    state = {"mode": "429"}

    def handler(req: httpx.Request) -> httpx.Response:
        if state["mode"] == "429":
            return httpx.Response(429, json={"error": "rate limited"})
        if state["mode"] == "500":
            return httpx.Response(500, json={"error": "internal server error"})
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": json.dumps(
                                        {
                                            "summary": "Recovered analysis",
                                            "threat_assessment": {
                                                "severity": "HIGH",
                                                "confidence": 0.9,
                                                "reasoning": "ok",
                                            },
                                            "attack_analysis": {
                                                "techniques": ["T1110"],
                                                "attack_stage": "Initial Access",
                                                "observed_behaviors": ["burst"],
                                            },
                                            "evidence": [
                                                {
                                                    "evidence_id": "ev-rec-1",
                                                    "source": "AEGIS",
                                                    "observation": "burst",
                                                    "supports": "T1110",
                                                }
                                            ],
                                            "uncertainties": [],
                                            "recommended_actions": [],
                                            "additional_data_required": [],
                                        }
                                    )
                                }
                            ]
                        }
                    }
                ]
            },
        )

    cfg = AISecurityConfig(enabled=True, provider="gemini", model="gemma-3-27b-it", api_key="k-test", max_retries=0)
    prov = GemmaProvider(config=cfg, client=httpx.Client(transport=httpx.MockTransport(handler)))
    eng = AISecurityReasoningEngine(provider=prov, config=cfg)
    ctx = ScopedSecurityContext(
        incident_id="inc-rec-1",
        source_id="rng-1",
        target_service="auth_service",
        incident_status="OPEN",
        deterministic_severity="HIGH",
        observed_techniques=["T1110"],
        evidence_items=[
            ContextEvidenceRef(
                evidence_id="ev-rec-1",
                evidence_type="detection",
                source="AEGIS",
                timestamp="2026-12-12T00:00:00+00:00",
                summary="burst",
            )
        ],
        valid_evidence_ids={"ev-rec-1"},
    )

    for mode in ("429", "500"):
        state["mode"] = mode
        fb, err = eng.reason(ctx)
        assert fb.model_metadata.origin == ResponseOrigin.DETERMINISTIC_FALLBACK
        assert err is not None

    state["mode"] = "ok"
    recovered, err_ok = eng.reason(ctx)
    assert err_ok is None
    assert recovered.model_metadata.origin == ResponseOrigin.AI_INFERENCE
    assert recovered.validation_status == "VERIFIED"
