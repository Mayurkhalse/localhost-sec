# Security Acceptance Matrix (Sprint 15)

| Control / Requirement | Implementation | Verification Evidence | Status |
| :--- | :--- | :--- | :--- |
| PostgreSQL WAL Archiving & PITR | `deploy/postgres/postgresql.pitr.conf`, `docker-compose.prod.yml`, `scripts/pitr_recovery.py` | `test_postgres_real_wal_pitr_recovery_docker` (2-container Docker PITR drill) | **PASS** |
| Off-Host Encrypted Backups (`BXENC1`) | `backend/app/ops/backup_scheduler.py` | `test_offhost_encrypted_backup_scheduler_and_retention` (HMAC + wrong-key rejection + retention) | **PASS** |
| Prometheus `/metrics` & Alertmanager Webhook | `backend/app/api/routes_ops.py`, `deploy/monitoring/*` | `test_prometheus_metrics_alert_webhook_and_ops_incidents` (RBAC + webhook lifecycle) | **PASS** |
| Secrets Provider Fail-Closed & Redaction | `backend/app/ops/secrets_provider.py` (`trust_env=False`) | `test_secrets_provider_env_and_vault_fail_closed` (HTTP 403, rotation, outage) | **PASS** |
| RL Checkpoint Safe Loading (`B614`) | `backend/app/rl/ppo_agent.py` (`weights_only=True`) | `bandit` + `test_ppo_agent.py` | **PASS** |
| Python Dependency Audit | `pip-audit -r backend/requirements.txt` | `pip-audit.json` (`0` known vulnerabilities) | **PASS** |
| Frontend Dependency Audit | `npm audit --json` | `npm-audit.json` (`6` findings: 2 critical, 1 high, 3 moderate) | **TRACKED** |
| Multi-Instance Load & Chaos Failover | `chaos-1` + `chaos-2` Uvicorn instances | `test_sustained_mixed_load_and_chaos_resilience` (`100` reqs, `0` errs, `130.5 rps`) | **PASS** |
| Full Backend Non-Live Suite | `pytest -m "not live_provider"` | `172 passed, 4 deselected` | **PASS** |
| Frontend Lint, Typecheck, Vitest, Build | `eslint`, `tsc`, `vitest`, `vite build` | `10 passed`, build succeeded | **PASS** |
| Browser E2E Suite | Playwright Chromium against fresh Uvicorn (`:8020`) | `11 passed` (`21.7s`) | **PASS** |
