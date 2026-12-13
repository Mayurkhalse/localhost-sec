"""
Gemma / Gemini / OpenAI-Compatible Provider Implementation.
Enforces bounded timeouts, jittered exponential backoff with Retry-After,
bounded concurrency, circuit breaker (CLOSED/OPEN/HALF_OPEN), and credential redaction.
"""

import logging
import random
import re
import threading
import time
import uuid
from enum import Enum
from typing import Any, Dict, Optional

import httpx

from backend.app.ai_security.config import AISecurityConfig
from backend.app.ai_security.exceptions import ProviderTimeoutError, ProviderUnavailableError
from backend.app.ai_security.provider import AIModelProvider, ProviderGenerationResult
from backend.app.ai_security.schemas import OperatingState, ProviderHealthStatus

logger = logging.getLogger("localhost.ai_provider")

_KEY_QS_RE = re.compile(r"([?&]key=)[^&\s]+", re.IGNORECASE)
_RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


class CircuitState(str, Enum):
    CLOSED = "CLOSED"
    OPEN = "OPEN"
    HALF_OPEN = "HALF_OPEN"


class ProviderCircuitBreaker:
    """Thread-safe circuit breaker for transient upstream provider outages."""

    def __init__(self, failure_threshold: int = 3, recovery_timeout_s: float = 30.0) -> None:
        self.failure_threshold = max(1, failure_threshold)
        self.recovery_timeout_s = max(0.01, recovery_timeout_s)
        self._lock = threading.Lock()
        self._state = CircuitState.CLOSED
        self._consecutive_failures = 0
        self._opened_at = 0.0
        self._half_open_probe_in_flight = False
        self.openings_count = 0
        self.recovery_count = 0

    def current_state(self) -> CircuitState:
        with self._lock:
            if self._state == CircuitState.OPEN and (time.monotonic() - self._opened_at) >= self.recovery_timeout_s:
                self._state = CircuitState.HALF_OPEN
                self._half_open_probe_in_flight = False
            return self._state

    def allow_request(self) -> bool:
        with self._lock:
            if self._state == CircuitState.OPEN:
                if (time.monotonic() - self._opened_at) >= self.recovery_timeout_s:
                    self._state = CircuitState.HALF_OPEN
                    self._half_open_probe_in_flight = True
                    return True
                return False
            if self._state == CircuitState.HALF_OPEN:
                if self._half_open_probe_in_flight:
                    return False
                self._half_open_probe_in_flight = True
                return True
            return True

    def record_success(self) -> None:
        with self._lock:
            if self._state == CircuitState.HALF_OPEN:
                self.recovery_count += 1
            self._state = CircuitState.CLOSED
            self._consecutive_failures = 0
            self._half_open_probe_in_flight = False

    def record_failure(self) -> None:
        with self._lock:
            self._half_open_probe_in_flight = False
            if self._state == CircuitState.HALF_OPEN:
                self._state = CircuitState.OPEN
                self._opened_at = time.monotonic()
                self.openings_count += 1
                return
            self._consecutive_failures += 1
            if self._consecutive_failures >= self.failure_threshold:
                if self._state != CircuitState.OPEN:
                    self.openings_count += 1
                self._state = CircuitState.OPEN
                self._opened_at = time.monotonic()

    def stats(self) -> Dict[str, Any]:
        st = self.current_state()
        return {
            "state": st.value,
            "consecutive_failures": self._consecutive_failures,
            "failure_threshold": self.failure_threshold,
            "recovery_timeout_s": self.recovery_timeout_s,
        }


def _redact_secrets(msg: str, api_key: str) -> str:
    cleaned = _KEY_QS_RE.sub(r"\1***", msg)
    if api_key:
        cleaned = cleaned.replace(api_key, "***")
    return cleaned


def _parse_retry_after(header_val: Optional[str]) -> Optional[float]:
    if not header_val:
        return None
    try:
        secs = float(header_val.strip())
        return max(0.0, min(30.0, secs))
    except ValueError:
        return None


class GemmaProvider(AIModelProvider):
    """Real HTTP inference provider supporting Gemini API, local Gemma (Ollama), and OpenAI-compat servers."""

    def __init__(self, config: Optional[AISecurityConfig] = None, client: Optional[httpx.Client] = None) -> None:
        self.config = config or AISecurityConfig.from_env()
        self._owns_client = client is None
        timeout = httpx.Timeout(
            connect=min(self.config.connect_timeout_s, self.config.timeout_s),
            read=self.config.timeout_s,
            write=min(10.0, self.config.timeout_s),
            pool=min(5.0, self.config.timeout_s),
        )
        self._client = client or httpx.Client(timeout=timeout)
        self._semaphore = threading.BoundedSemaphore(self.config.max_concurrent)
        self.circuit_breaker = ProviderCircuitBreaker(
            failure_threshold=self.config.circuit_failure_threshold,
            recovery_timeout_s=self.config.circuit_recovery_s,
        )
        self._stats_lock = threading.Lock()
        self._stats: Dict[str, int] = {
            "total_attempts": 0,
            "successful_requests": 0,
            "http_429_count": 0,
            "http_500_count": 0,
            "http_502_count": 0,
            "http_503_count": 0,
            "http_504_count": 0,
            "read_timeout_count": 0,
            "connection_failure_count": 0,
            "retry_success_count": 0,
        }
        self._last_call: Dict[str, Any] = {"status": "IDLE", "retry_count": 0}

    def _inc_stat(self, key: str, delta: int = 1) -> None:
        with self._stats_lock:
            self._stats[key] = self._stats.get(key, 0) + delta

    def reliability_stats(self) -> Dict[str, int]:
        with self._stats_lock:
            out = dict(self._stats)
        out["circuit_breaker_openings"] = self.circuit_breaker.openings_count
        out["provider_recovery_count"] = self.circuit_breaker.recovery_count
        return out

    def reset_reliability_stats(self) -> None:
        with self._stats_lock:
            for k in self._stats:
                self._stats[k] = 0
        self.circuit_breaker.openings_count = 0
        self.circuit_breaker.recovery_count = 0

    def get_last_call_telemetry(self) -> Dict[str, Any]:
        with self._stats_lock:
            return dict(self._last_call)

    def get_model_info(self) -> Dict[str, str]:
        return {
            "provider": self.config.provider,
            "model": self.config.model,
            "base_url": self.config.base_url,
            "circuit_state": self.circuit_breaker.current_state().value,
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

        cb_state = self.circuit_breaker.current_state()
        if cb_state == CircuitState.OPEN:
            return ProviderHealthStatus(
                operating_state=OperatingState.DEGRADED,
                provider=self.config.provider,
                model=self.config.model,
                credentials_configured=True,
                healthy=False,
                detail="Circuit breaker OPEN due to repeated upstream failures",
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
                detail=f"Provider reachable (circuit={cb_state.value})" if healthy else f"HTTP {resp.status_code}",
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
        self, system_instruction: str, user_prompt: str, max_output_tokens: int = 2048
    ) -> ProviderGenerationResult:
        if not self.config.enabled:
            raise ProviderUnavailableError("AI reasoning is disabled (BASTIONX_AI_ENABLED=false)")
        if not self.config.has_credentials():
            raise ProviderUnavailableError("AI provider credentials are not configured")

        if not self.circuit_breaker.allow_request():
            with self._stats_lock:
                self._last_call = {"status": "CIRCUIT_OPEN", "retry_count": 0}
            raise ProviderUnavailableError("Circuit breaker OPEN: provider temporarily bypassed")

        acquired = self._semaphore.acquire(timeout=min(5.0, self.config.timeout_s))
        if not acquired:
            with self._stats_lock:
                self._last_call = {"status": "OVERLOADED", "retry_count": 0}
            raise ProviderUnavailableError("Provider concurrency limit reached (overloaded)")

        try:
            tokens = min(max_output_tokens, self.config.max_output_tokens)
            deadline = time.monotonic() + self.config.retry_deadline_s
            last_exc: Optional[Exception] = None
            attempts_used = 0
            last_status = "UNKNOWN"

            for attempt in range(self.config.max_retries + 1):
                attempts_used = attempt + 1
                self._inc_stat("total_attempts")
                t0 = time.monotonic()
                try:
                    raw_text, usage = self._dispatch_request(system_instruction, user_prompt, tokens)
                    latency_ms = round((time.monotonic() - t0) * 1000.0, 2)
                    self._inc_stat("successful_requests")
                    if attempt > 0:
                        self._inc_stat("retry_success_count")
                    with self._stats_lock:
                        self._last_call = {"status": "HTTP_200", "retry_count": attempt}
                    self.circuit_breaker.record_success()
                    return ProviderGenerationResult(
                        raw_text=raw_text,
                        provider=self.config.provider,
                        model=self.config.model,
                        latency_ms=latency_ms,
                        token_usage=usage,
                        request_id=str(uuid.uuid4()),
                    )
                except httpx.TimeoutException as exc:
                    dt_ms = round((time.monotonic() - t0) * 1000.0, 2)
                    self._inc_stat("read_timeout_count")
                    last_status = "TIMEOUT"
                    last_exc = ProviderTimeoutError(
                        _redact_secrets(
                            f"Provider timeout on attempt {attempt + 1} ({dt_ms}ms): {exc}",
                            self.config.api_key,
                        )
                    )
                    if not self._sleep_backoff(attempt, None, deadline):
                        break
                except httpx.HTTPStatusError as exc:
                    status_code = exc.response.status_code
                    dt_ms = round((time.monotonic() - t0) * 1000.0, 2)
                    retry_after = _parse_retry_after(exc.response.headers.get("Retry-After"))
                    last_status = f"HTTP_{status_code}"
                    if status_code in (429, 500, 502, 503, 504):
                        self._inc_stat(f"http_{status_code}_count")
                    last_exc = ProviderUnavailableError(
                        f"Provider HTTP {status_code} on attempt {attempt + 1} ({dt_ms}ms, model={self.config.model})"
                    )
                    logger.warning(
                        "AI provider HTTP %d (provider=%s, model=%s, attempt=%d, duration_ms=%.1f)",
                        status_code,
                        self.config.provider,
                        self.config.model,
                        attempt + 1,
                        dt_ms,
                    )
                    # Do not retry permanent 4xx errors (400/401/403/404)
                    if status_code not in _RETRYABLE_STATUS_CODES:
                        break
                    if not self._sleep_backoff(attempt, retry_after, deadline):
                        break
                except (httpx.HTTPError, ValueError) as exc:
                    dt_ms = round((time.monotonic() - t0) * 1000.0, 2)
                    if isinstance(exc, httpx.ConnectError):
                        self._inc_stat("connection_failure_count")
                        last_status = "CONNECT_ERROR"
                    else:
                        last_status = type(exc).__name__
                    last_exc = ProviderUnavailableError(
                        _redact_secrets(
                            f"Provider error on attempt {attempt + 1} ({dt_ms}ms): {exc}",
                            self.config.api_key,
                        )
                    )
                    if not self._sleep_backoff(attempt, None, deadline):
                        break

            with self._stats_lock:
                self._last_call = {"status": last_status, "retry_count": max(0, attempts_used - 1)}
            # Only record circuit breaker failure on transient/network errors (not 400/401/403/404)
            self.circuit_breaker.record_failure()
            if isinstance(last_exc, ProviderTimeoutError):
                raise last_exc
            raise last_exc or ProviderUnavailableError("Provider failed without response")
        finally:
            self._semaphore.release()

    def _sleep_backoff(self, attempt: int, retry_after: Optional[float], deadline: float) -> bool:
        if attempt >= self.config.max_retries:
            return False
        remaining = deadline - time.monotonic()
        if remaining <= 0.05:
            return False
        base = min(8.0, 0.5 * (2**attempt))
        jittered = random.uniform(0.5 * base, base)
        delay = retry_after if retry_after is not None else jittered
        delay = min(delay, remaining)
        if delay > 0:
            time.sleep(delay)
        return True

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


def build_provider(config: Optional[AISecurityConfig] = None) -> AIModelProvider:
    """Configuration-driven provider factory (keeps reasoning engine decoupled from transport)."""
    cfg = config or AISecurityConfig.from_env()
    return GemmaProvider(config=cfg)
