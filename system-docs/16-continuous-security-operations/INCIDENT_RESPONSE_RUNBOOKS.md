# Operational Incident Response Runbooks

---

## RB-1: PostgreSQL Connectivity / Pool Exhaustion (`BastionXDatabaseDown`)
1. Check `GET /api/v1/health/ready` and `GET /metrics` (`bastionx_db_up`).
2. Inspect PostgreSQL container logs (`docker compose -f docker-compose.prod.yml logs postgres`).
3. Verify connection pool saturation and active locks (`SELECT count(*) FROM pg_stat_activity`).
4. If data corruption or accidental destructive write occurred, follow **RB-2 (PITR Recovery)**.

## RB-2: Point-in-Time Recovery (`BastionXPostgresPITR`)
1. Stop API and worker instances to halt new writes.
2. Identify target timestamp prior to corruption.
3. Run `python scripts/pitr_recovery.py` to validate basebackup + WAL archive and generate `postgresql.auto.conf` recovery settings (`restore_command`, `recovery_target_time`, `recovery_target_action = 'promote'`).
4. Start recovery PostgreSQL instance, verify row integrity, and re-point API/worker instances.

## RB-3: Backup Freshness / Encryption Failure (`BastionXBackupStale`)
1. Inspect `GET /api/v1/ops/backups/status` and `bastionx_backup_age_seconds` in `/metrics`.
2. Verify off-host object store reachability and `BASTIONX_BACKUP_HMAC_KEY` / `BASTIONX_BACKUP_ENC_KEY`.
3. Trigger manual backup and verify `BXENC1` decryption + HMAC verification (`verify_backup`).

## RB-4: API Instance Crash / High 5xx (`BastionXApiInstanceDown`)
1. Confirm remaining replica (`api-1` or `api-2`) serves `HTTP 200` on `/api/v1/health/ready`.
2. Inspect `POST /api/v1/ops/alerts/webhook` incident state via `GET /api/v1/ops/incidents`.
3. Restart failed container (`docker compose -f docker-compose.prod.yml up -d --no-deps api-2`) and resolve incident via `POST /api/v1/ops/incidents/{id}/resolve`.

## RB-5: Vault Secrets Provider Unavailability (`BastionXSecretsFailure`)
1. Confirm `VaultKV2SecretsProvider` fails closed (`SecretNotFoundError`) without leaking tokens (`redact_secret`).
2. Verify Vault seal status, token TTL, and network reachability (direct, `trust_env=False`).
3. Restore Vault availability or fail over to `EnvSecretsProvider` under change-control approval.
