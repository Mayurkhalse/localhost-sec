# Disaster Recovery Runbook

## 1. PostgreSQL Restore Procedure

```bash
python -m scripts.backup_restore verify --file ./backups/bastionx-backup-<ts>.json.gz
python -m scripts.backup_restore restore --file ./backups/bastionx-backup-<ts>.json.gz --target-url postgresql+psycopg2://<user>:<pass>@<host>:5432/<db>
```

## 2. Recovery Verification Checklist

1. Confirm `schema_migrations` includes `008_sprint_12_distributed`.
2. Verify `/api/v1/health/ready` returns `200` (`database: ok`).
3. Start `worker-1` and `worker-2`; confirm `distributed_jobs` and `transactional_outbox` drain cleanly.

## 3. RPO & RTO Targets

- **RPO:** Equal to scheduled backup interval (e.g. 1h / 24h for logical backups; 0 for committed PostgreSQL transactions under disk persistence).
- **RTO:** `< 5 minutes` for single-host container restart or logical restore into a clean database (verified in `test_postgres_backup_verify_and_restore_to_clean_database`).
