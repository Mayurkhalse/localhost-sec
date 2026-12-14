# Sprint 15 Plan — Continuous Security Operations, Reliability & Production Acceptance

**Sprint:** Final Sprint 15  
**Branch:** `main`  
**Base Commit:** `e84c0b9`  
**Status:** Executed & Verified  

---

## 1. Mandate & Scope

Sprint 15 is the final planned engineering sprint for BastionX. Rather than introducing new AI models, detection engines, or simulation capabilities, Sprint 15 closes the remaining operational gaps required for a **Controlled Production Pilot**:

- **Workstream A — PostgreSQL WAL Archiving & Point-in-Time Recovery (PITR):** Configure PostgreSQL 16 `wal_level=replica`, `archive_mode=on`, and `archive_command`, provide `scripts/pitr_recovery.py`, and execute a real Docker-based PITR recovery drill.
- **Workstream B — Automated Off-Host Encrypted Backup Operations:** Implement `BackupSchedulerService` with `BXENC1` (HMAC-SHA256-CTR + Encrypt-then-MAC) encryption, `OffHostObjectStoreAdapter`, bounded retries, retention preserving `last_known_good_key`, audit events, and freshness/failure metrics.
- **Workstream C — Prometheus Metrics & Alertmanager:** Expose `GET /metrics` (Prometheus text exposition), `POST /api/v1/ops/alerts/webhook`, operational incident endpoints under `/api/v1/ops/incidents`, and deployable `prometheus.yml`, `alert_rules.yml` (13 rules), and `alertmanager.yml`.
- **Workstream D — Secrets Management Abstraction:** Implement `EnvSecretsProvider`, `VaultKV2SecretsProvider` (using `httpx.Client(trust_env=False)` so Vault tokens never traverse proxy env vars), `redact_secret`, `SecretNotFoundError`, and `build_secrets_provider`.
- **Workstream E — High Availability & Deployment Resilience:** Document multi-instance topology (`api-1`, `api-2`, `worker-1`, `worker-2`, Nginx upstream, PostgreSQL WAL, Redis, Neo4j) and validate `docker-compose.yml` and `docker-compose.prod.yml`.
- **Workstream F — Continuous Vulnerability Management & SBOMs:** Run `bandit`, `pip-audit`, and `npm audit`; remediate Bandit `B614` (`torch.load(..., weights_only=True)` in `backend/app/rl/ppo_agent.py`); generate `sbom-backend.json` and `sbom-frontend.json`.
- **Workstream G — Sustained Load & Chaos Testing:** Execute 100-request mixed concurrent load across two live Uvicorn instances (`chaos-1` and `chaos-2`) and verify zero-downtime failover when `chaos-2` is terminated.
- **Workstream H — Operational Incident Response & Final Acceptance:** Author runbooks, security acceptance matrix, pilot readiness assessment, and final audit report.

---

## 2. Non-Negotiable Safety Constraints

- Preserve `docker-compose.yml`, `.env`, `models/checkpoints/*.pt`, `frontend/test-results/`, and `frontend/dist/`.
- No `git reset --hard`, `git clean -fd`, force-push, history rewriting, or `git add -A`.
- Do not push, tag, or create GitHub releases automatically.
- Never weaken assertions or fabricate PITR/Vault/HA evidence.
