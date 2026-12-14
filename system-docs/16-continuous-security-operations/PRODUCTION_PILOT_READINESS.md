# BastionX Production Pilot Readiness Assessment

**Verdict:** **ACCEPTED FOR CONTROLLED PRODUCTION PILOT**  
*(Not unrestricted general-availability production without external Vault cluster, off-host S3 bucket, and frontend `npm audit` remediation.)*

---

## 1. Evidence Summary

- **Backend Full Non-Live Suite (`pytest -m "not live_provider"`):** `172 passed, 4 deselected` (0 failures).
- **Sprint 15 Ops & PITR Suite (`test_sprint_15_ops_and_pitr.py`):** `5/5 passed` (`33.04s`), including real two-container PostgreSQL 16 WAL/PITR recovery (`18.03s`), `BXENC1` encrypted off-host backup & retention, Prometheus `/metrics` + Alertmanager webhook + RBAC, `VaultKV2SecretsProvider` fail-closed drill, and 100-request concurrent mixed load + chaos kill (`130.5 req/s`, `0` errors).
- **Frontend Unit, Lint, Typecheck & Build:** `eslint` clean, `tsc --noEmit` clean, Vitest `10/10 passed`, `vite build` succeeded.
- **Playwright Browser E2E:** `11/11 passed` (`21.7s`) against a fresh Uvicorn server on port `8020`.
- **Static & Supply Chain:** `ruff check --select F821 backend/` clean, `ruff check` & `ruff format --check` clean on Sprint 15 files, `mypy` clean (`0` issues in 8 files), `pip-audit` `0` vulnerabilities, `bandit` `B614` remediated (`weights_only=True`).
- **Docker Compose Validation:** `docker compose config --quiet` and `docker compose -f docker-compose.prod.yml --env-file .env.production.example config --quiet` both valid.

---

## 2. Explicit Pilot Conditions & Known Limitations

1. **External Infrastructure:** Controlled pilot requires provisioning a real off-host S3-compatible bucket and external HashiCorp Vault / KMS instance (drills used `OffHostObjectStoreAdapter` and local HTTP Vault KV v2 test server).
2. **Frontend Dependency Advisories:** `npm audit` reported 6 transitive/build advisories (2 critical, 1 high, 3 moderate) tracked in [npm-audit.json](./npm-audit.json) for remediation prior to general availability.
3. **CI Unit Job Test Order:** Running `pytest backend/tests/ -m "not integration and not e2e and not live_provider"` against a live authenticated Redis instance can trigger `429` in `test_oversized_body_login_rate_limit_and_validation_hardening` when preceding tests share `rl:login:testclient` within 60s (`test_auth_rbac_and_api_security.py` passes `3/3` standalone and `172/172` passed in full non-live run).
4. **Live Hosted Gemma Provider:** `live_provider` tests (`4` deselected) remain dependent on external Google Gemini API quota/availability; deterministic fallback handles outages safely.
