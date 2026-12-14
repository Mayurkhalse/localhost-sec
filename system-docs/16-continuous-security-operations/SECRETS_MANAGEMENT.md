# Secrets Management Architecture

---

## 1. Provider Abstraction

Implemented in [secrets_provider.py](../../backend/app/ops/secrets_provider.py):
- `EnvSecretsProvider`: Reads secrets from environment variables; raises `SecretNotFoundError` when `required=True` and unset.
- `VaultKV2SecretsProvider`: Retrieves secrets from HashiCorp Vault KV v2 (`/v1/{mount}/data/{secret_path}`) using `X-Vault-Token` and `httpx.Client(trust_env=False, timeout=...)` so Vault tokens never traverse ambient `HTTP_PROXY` / `HTTPS_PROXY` environment variables.
  - Returns `SecretNotFoundError` on `401`/`403`, non-`200` HTTP status, malformed JSON, or network timeout (fail-closed).
- `build_secrets_provider()`: Selects provider based on configuration (`env` vs `vault`).
- `redact_secret(value)`: Masks secrets for safe logging (`"super-secret-value"` -> `"su***ue"`, `None` -> `"[UNSET]"`).

---

## 2. Verification

`backend/tests/production/test_sprint_15_ops_and_pitr.py::test_secrets_provider_env_and_vault_fail_closed` (**PASSED**) verifies:
- `redact_secret` masking and unset handling.
- `EnvSecretsProvider` fail-closed behavior on missing required secrets.
- `VaultKV2SecretsProvider` retrieval, `403` denial, secret rotation refresh, and connection outage fail-closed behavior against a local HTTP Vault KV v2 test server.
