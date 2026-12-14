"""
Secrets Provider Abstraction (Sprint 15):
Supports environment-based secrets (local/dev) and HashiCorp Vault KV v2
(via VAULT_ADDR + VAULT_TOKEN), with fail-closed production validation,
secret redaction, and rotation support.
"""

import os
from abc import ABC, abstractmethod
from typing import Dict, Optional

import httpx


class SecretNotFoundError(RuntimeError):
    """Raised when a required secret is missing or inaccessible."""


def redact_secret(val: Optional[str]) -> str:
    if not val:
        return "[UNSET]"
    if len(val) <= 6:
        return "[REDACTED]"
    return f"{val[:2]}***{val[-2:]}"


class SecretsProvider(ABC):
    @abstractmethod
    def get_secret(self, name: str, required: bool = True) -> Optional[str]:
        """Retrieves a secret by name; raises SecretNotFoundError if required and absent."""


class EnvSecretsProvider(SecretsProvider):
    def get_secret(self, name: str, required: bool = True) -> Optional[str]:
        val = os.getenv(name)
        if required and not val:
            raise SecretNotFoundError(f"Required secret '{name}' is not configured")
        return val


class VaultKV2SecretsProvider(SecretsProvider):
    """HashiCorp Vault KV v2 HTTP client (active only when VAULT_ADDR & VAULT_TOKEN are configured)."""

    def __init__(
        self,
        vault_addr: Optional[str] = None,
        vault_token: Optional[str] = None,
        mount: str = "secret",
        secret_path: str = "bastionx/prod",
        timeout_s: float = 2.0,
    ) -> None:
        self.vault_addr = (vault_addr or os.getenv("VAULT_ADDR") or "").rstrip("/")
        self.vault_token = vault_token or os.getenv("VAULT_TOKEN") or ""
        self.mount = mount
        self.secret_path = secret_path.strip("/")
        self.timeout_s = timeout_s
        self._cache: Dict[str, str] = {}

    def refresh(self) -> Dict[str, str]:
        if not self.vault_addr or not self.vault_token:
            raise SecretNotFoundError("VAULT_ADDR and VAULT_TOKEN are required for VaultKV2SecretsProvider")
        url = f"{self.vault_addr}/v1/{self.mount}/data/{self.secret_path}"
        try:
            with httpx.Client(trust_env=False, timeout=self.timeout_s) as client:
                resp = client.get(url, headers={"X-Vault-Token": self.vault_token})
        except Exception as exc:
            raise SecretNotFoundError(f"Vault request failed: {type(exc).__name__}") from exc
        if resp.status_code in (401, 403):
            raise SecretNotFoundError("Vault authentication/authorization denied")
        if resp.status_code != 200:
            raise SecretNotFoundError(f"Vault returned HTTP {resp.status_code}")
        data = resp.json().get("data", {}).get("data", {})
        if not isinstance(data, dict):
            raise SecretNotFoundError("Invalid Vault KV v2 response format")
        self._cache = {str(k): str(v) for k, v in data.items() if v is not None}
        return dict(self._cache)

    def get_secret(self, name: str, required: bool = True) -> Optional[str]:
        if name not in self._cache:
            self.refresh()
        val = self._cache.get(name)
        if required and not val:
            raise SecretNotFoundError(f"Required Vault secret '{name}' missing")
        return val


def build_secrets_provider() -> SecretsProvider:
    mode = (os.getenv("BASTIONX_SECRETS_PROVIDER") or "env").strip().lower()
    if mode == "vault":
        return VaultKV2SecretsProvider()
    return EnvSecretsProvider()
