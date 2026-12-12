"""
Gemma / Gemini / OpenAI-Compatible Provider Implementation.
Enforces bounded timeouts, bounded retries, and credential redaction.
"""

import re
import time
from typing import Any, Dict, Optional

import httpx

from backend.app.ai_security.config import AISecurityConfig
from backend.app.ai_security.exceptions import ProviderTimeoutError, ProviderUnavailableError
from backend.app.ai_security.provider import AIModelProvider, ProviderGenerationResult
from backend.app.ai_security.schemas import OperatingState, ProviderHealthStatus

_KEY_QS_RE = re.compile(r"([?&]key=)[^&\s]+", re.IGNORECASE)


def _redact_secrets(msg: str, api_key: str) -> str:
    cleaned = _KEY_QS_RE.sub(r"\1***", msg)
    if api_key:
        cleaned = cleaned.replace(api_key, "***")
    return cleaned


class GemmaProvider(AIModelProvider):
    """Real HTTP inference provider supporting Gemini API, local Gemma (Ollama), and OpenAI-compat servers."""

    def __init__(self, config: Optional[AISecurityConfig] = None, client: Optional[httpx.Client] = None) -> None:
        self.config = config or AISecurityConfig.from_env()
        self._owns_client = client is None
        self._client = client or httpx.Client(timeout=self.config.timeout_s)

    def get_model_info(self) -> Dict[str, str]:
        return {
            "provider": self.config.provider,
            "model": self.config.model,
            "base_url": self.config.base_url,
        }

    def health_check(self) -> ProviderHealthStatus:
        if not self.config.enabled:
            return ProviderHealthStatus(
                operating_state=OperatingState.DISABLED,
                provider=self.config.provider,
                model=self.config.model,
                credentials_configured=self.config.has_credentials(),
                healthy=False,
                detail="AI reasoning disabled via BASTIONX_AI_ENABLED=false",
            )
        if not self.config.has_credentials():
            return ProviderHealthStatus(
                operating_state=OperatingState.OFFLINE,
                provider=self.config.provider,
                model=self.config.model,
                credentials_configured=False,
                healthy=False,
                detail="Missing provider API key or local endpoint configuration",
            )

        t0 = time.monotonic()
        try:
            if self.config.provider == "gemma_local":
                resp = self._client.get(f"{self.config.base_url}/api/tags", timeout=min(5.0, self.config.timeout_s))
            elif self.config.provider == "gemini":
                resp = self._client.get(
                    f"{self.config.base_url}/v1beta/models/{self.config.model}",
                    headers={"x-goog-api-key": self.config.api_key},
                    timeout=min(5.0, self.config.timeout_s),
                )
            else:
                resp = self._client.get(
                    f"{self.config.base_url}/v1/models",
                    headers={"Authorization": f"Bearer {self.config.api_key}"},
                    timeout=min(5.0, self.config.timeout_s),
                )
            latency_ms = round((time.monotonic() - t0) * 1000.0, 2)
            healthy = resp.status_code == 200
            return ProviderHealthStatus(
                operating_state=OperatingState.ONLINE if healthy else OperatingState.DEGRADED,
                provider=self.config.provider,
                model=self.config.model,
                credentials_configured=True,
                healthy=healthy,
                latency_ms=latency_ms,
                detail="Provider reachable" if healthy else f"HTTP {resp.status_code}",
            )
        except Exception as exc:
            return ProviderHealthStatus(
                operating_state=OperatingState.OFFLINE,
                provider=self.config.provider,
                model=self.config.model,
                credentials_configured=True,
                healthy=False,
                detail=_redact_secrets(f"{type(exc).__name__}: {exc}", self.config.api_key),
            )

    def generate(
        self, system_instruction: str, user_prompt: str, max_output_tokens: int = 1024
    ) -> ProviderGenerationResult:
        if not self.config.enabled:
            raise ProviderUnavailableError("AI reasoning is disabled (BASTIONX_AI_ENABLED=false)")
        if not self.config.has_credentials():
            raise ProviderUnavailableError("AI provider credentials are not configured")

        tokens = min(max_output_tokens, self.config.max_output_tokens)
        last_exc: Optional[Exception] = None

        for attempt in range(self.config.max_retries + 1):
            t0 = time.monotonic()
            try:
                raw_text, usage = self._dispatch_request(system_instruction, user_prompt, tokens)
                latency_ms = round((time.monotonic() - t0) * 1000.0, 2)
                return ProviderGenerationResult(
                    raw_text=raw_text,
                    provider=self.config.provider,
                    model=self.config.model,
                    latency_ms=latency_ms,
                    token_usage=usage,
                )
            except httpx.TimeoutException as exc:
                last_exc = ProviderTimeoutError(
                    _redact_secrets(f"Provider timeout on attempt {attempt + 1}: {exc}", self.config.api_key)
                )
            except (httpx.HTTPError, ValueError) as exc:
                last_exc = ProviderUnavailableError(
                    _redact_secrets(f"Provider error on attempt {attempt + 1}: {exc}", self.config.api_key)
                )
                if attempt < self.config.max_retries:
                    time.sleep(0.5 * (attempt + 1))

        if isinstance(last_exc, ProviderTimeoutError):
            raise last_exc
        raise last_exc or ProviderUnavailableError("Provider failed without response")

    def _dispatch_request(
        self, system_instruction: str, user_prompt: str, max_tokens: int
    ) -> tuple[str, Dict[str, int]]:
        if self.config.provider == "gemini":
            url = f"{self.config.base_url}/v1beta/models/{self.config.model}:generateContent"
            body: Dict[str, Any] = {
                "system_instruction": {"parts": [{"text": system_instruction}]},
                "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                "generationConfig": {
                    "temperature": 0.1,
                    "maxOutputTokens": max_tokens,
                    "responseMimeType": "application/json",
                },
            }
            resp = self._client.post(
                url,
                headers={"x-goog-api-key": self.config.api_key},
                json=body,
            )
            resp.raise_for_status()
            data = resp.json()
            candidates = data.get("candidates") or []
            if not candidates:
                raise ValueError("Gemini response contained no candidates")
            parts = candidates[0].get("content", {}).get("parts", [])
            non_thought_parts = [str(p.get("text", "")) for p in parts if not p.get("thought") and p.get("text")]
            text = "".join(non_thought_parts) if non_thought_parts else "".join(str(p.get("text", "")) for p in parts)
            umeta = data.get("usageMetadata", {})
            usage = {
                "prompt_tokens": int(umeta.get("promptTokenCount", 0)),
                "output_tokens": int(umeta.get("candidatesTokenCount", 0)),
            }
            return text, usage

        if self.config.provider == "gemma_local":
            url = f"{self.config.base_url}/api/generate"
            body = {
                "model": self.config.model,
                "system": system_instruction,
                "prompt": user_prompt,
                "format": "json",
                "stream": False,
                "options": {"temperature": 0.1, "num_predict": max_tokens},
            }
            resp = self._client.post(url, json=body)
            resp.raise_for_status()
            data = resp.json()
            return str(data.get("response", "")), {
                "prompt_tokens": int(data.get("prompt_eval_count", 0)),
                "output_tokens": int(data.get("eval_count", 0)),
            }

        # openai_compat
        url = f"{self.config.base_url}/v1/chat/completions"
        body = {
            "model": self.config.model,
            "temperature": 0.1,
            "max_tokens": max_tokens,
            "messages": [
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": user_prompt},
            ],
        }
        resp = self._client.post(
            url,
            headers={"Authorization": f"Bearer {self.config.api_key}"},
            json=body,
        )
        resp.raise_for_status()
        data = resp.json()
        choices = data.get("choices") or []
        if not choices:
            raise ValueError("OpenAI-compatible response contained no choices")
        text = str(choices[0].get("message", {}).get("content", ""))
        umeta = data.get("usage", {})
        usage = {
            "prompt_tokens": int(umeta.get("prompt_tokens", 0)),
            "output_tokens": int(umeta.get("completion_tokens", 0)),
        }
        return text, usage

    def close(self) -> None:
        if self._owns_client:
            self._client.close()
