# Sprint 08 — Data Retention & Lifecycle Governance

Implemented in [retention_service.py](../../backend/app/enterprise/retention_service.py) (`RetentionPolicy` / `retention_policies`).

- **Supported Scoped Targets:** `hunts`, `anomalies`, `attack_graphs`.
- **Protected Records:** `EnterpriseAuditEvent` and active/open `InvestigationRecord` rows are never deleted by retention jobs.
- **Safeguards:** Tenant-scoped queries (`scope_id == tenant_id`), `legal_hold` exemption (`skipped: "LEGAL_HOLD"`), `dry_run` preview mode, bounded batch size (`<= 500`), and mandatory `EnterpriseAuditEvent` logging (`RETENTION_DRY_RUN` / `RETENTION_EXECUTED`).
- **Backup & Restore:** PostgreSQL 16 volume backups (`pg_dump`) should be taken before disabling `legal_hold` on regulated tenants.
