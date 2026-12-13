"""
Configuration management for Domain C AI Security Reasoning.
Never exposes API keys in logs, repr, or serialized responses.
"""

import os
from dataclasses import dataclass, field
from dotenv import load_dotenv

from backend.app.ai_security.exceptions import AIConfigurationError

SUPPORTED_PROVIDERS = ("gemini", "gemma_local", "openai_compat")


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _is_placeholder_key(val: str) -> bool:
    lowered = val.strip().lower()
    return not lowered or lowered.startswith("your_key_") or lowered == "changeme"


@dataclass(frozen=True)
class AISecurityConfig:
    enabled: bool = True
    provider: str = "gemini"  # "gemini" | "gemma_local" | "openai_compat"
    model: str = "gemma-4-26b-a4b-it"
    api_key: str = field(default="", repr=False)
    base_url: str = ""
    timeout_s: float = 90.0
    connect_timeout_s: float = 5.0
    max_retries: int = 2
    retry_deadline_s: float = 150.0
    max_concurrent: int = 4
    circuit_failure_threshold: int = 3
    circuit_recovery_s: float = 30.0
    max_output_tokens: int = 4096
    fallback_enabled: bool = True

    def __post_init__(self) -> None:
        if self.provider not in SUPPORTED_PROVIDERS:
            raise AIConfigurationError(
                f"Unsupported AI provider '{self.provider}'. Supported: {', '.join(SUPPORTED_PROVIDERS)}"
            )
        if not self.base_url:
            default_url = (
                "http://127.0.0.1:11434"
                if self.provider == "gemma_local"
                else "https://generativelanguage.googleapis.com"
            )
            object.__setattr__(self, "base_url", default_url)

    @classmethod
    def from_env(cls) -> "AISecurityConfig":
        load_dotenv()
        raw_key = os.getenv("BASTIONX_AI_API_KEY") or os.getenv("GEMMA_API_KEY") or os.getenv("LOCALHOST_KEY1") or ""
        clean_key = "" if _is_placeholder_key(raw_key) else raw_key.strip()
        provider = (os.getenv("BASTIONX_AI_PROVIDER") or "gemini").strip().lower()
        default_model = "gemma3:4b" if provider == "gemma_local" else "gemma-4-26b-a4b-it"
        default_url = (
            "http://127.0.0.1:11434" if provider == "gemma_local" else "https://generativelanguage.googleapis.com"
        )
        return cls(
            enabled=_env_bool("BASTIONX_AI_ENABLED", True),
            provider=provider,
            model=(os.getenv("BASTIONX_AI_MODEL") or default_model).strip(),
            api_key=clean_key,
            base_url=(os.getenv("BASTIONX_AI_BASE_URL") or default_url).strip().rstrip("/"),
            timeout_s=max(1.0, float(os.getenv("BASTIONX_AI_TIMEOUT", "90.0"))),
            connect_timeout_s=max(1.0, float(os.getenv("BASTIONX_AI_CONNECT_TIMEOUT", "5.0"))),
            max_retries=max(0, min(5, int(os.getenv("BASTIONX_AI_MAX_RETRIES", "2")))),
            retry_deadline_s=max(1.0, float(os.getenv("BASTIONX_AI_RETRY_DEADLINE", "150.0"))),
            max_concurrent=max(1, min(32, int(os.getenv("BASTIONX_AI_MAX_CONCURRENT", "4")))),
            circuit_failure_threshold=max(1, int(os.getenv("BASTIONX_AI_CB_THRESHOLD", "3"))),
            circuit_recovery_s=max(1.0, float(os.getenv("BASTIONX_AI_CB_RECOVERY_S", "30.0"))),
            max_output_tokens=max(128, min(8192, int(os.getenv("BASTIONX_AI_MAX_OUTPUT_TOKENS", "4096")))),
            fallback_enabled=_env_bool("BASTIONX_AI_FALLBACK_ENABLED", True),
        )

    def has_credentials(self) -> bool:
        if self.provider == "gemma_local":
            return bool(self.base_url)
        return bool(self.api_key)

    def safe_public_dict(self) -> dict:
        return {
            "enabled": self.enabled,
            "provider": self.provider,
            "model": self.model,
            "base_url": self.base_url,
            "timeout_s": self.timeout_s,
            "max_retries": self.max_retries,
            "max_output_tokens": self.max_output_tokens,
            "fallback_enabled": self.fallback_enabled,
            "credentials_configured": self.has_credentials(),
        }
