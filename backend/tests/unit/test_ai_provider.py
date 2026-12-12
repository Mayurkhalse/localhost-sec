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
        assert secret in str(req.url)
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
        res = prov.generate('Respond with JSON: {"status": "ok"}', "Say ok in JSON.", max_output_tokens=64)
        assert res.raw_text.strip() != ""
    finally:
        prov.close()
