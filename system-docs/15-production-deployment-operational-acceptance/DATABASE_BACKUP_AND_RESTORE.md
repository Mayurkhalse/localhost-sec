# PostgreSQL Backup & Restore

## Implementation (`backend/app/ops/backup_restore.py`, `scripts/backup_restore.py`)

- **Backup Creation:** Exports `schema_migrations` and all ORM tables in foreign-key topological order (`Base.metadata.sorted_tables`) into a gzip-compressed JSON bundle (`bastionx-backup-<ts>-<id>.json.gz`) with a `.meta.json` sidecar containing `sha256`, optional `hmac_sha256`, and per-table row counts.
- **Retention:** Automatically retains the newest `retention_keep` backups and prunes older pairs.
- **Verification:** `verify_backup()` validates SHA-256 and HMAC-SHA256 signatures before restore.
- **Restore:** `restore_backup()` initializes schema and restores all tables atomically inside a single database transaction.
- **Limitation:** Logical snapshot backups provide RPO equal to backup interval; point-in-time recovery (PITR) is not claimed without PostgreSQL WAL archiving.

## Verified Restore Evidence (`test_postgres_backup_verify_and_restore_to_clean_database`)

- Created HMAC-signed backup of live PostgreSQL (`5433`) containing multi-tenant organizations, `distributed_jobs`, and `transactional_outbox`.
- Verified tampered HMAC rejection (`ValueError`).
- Restored into a separate clean PostgreSQL database (`bastionx_dr_*`), verified `008_sprint_12_distributed` in `schema_migrations`, verified row counts across all tables, and dropped the temporary DR database cleanly.
