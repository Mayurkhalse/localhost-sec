# Backup & Restore Drill Results (Sprint 15)

---

## 1. PostgreSQL 16 WAL-Archiving & PITR Drill

- **Test:** `backend/tests/production/test_sprint_15_ops_and_pitr.py::test_postgres_real_wal_pitr_recovery_docker`
- **Environment:** Ephemeral two-container `postgres:16-alpine` drill (isolated from `localhost-postgres`).
- **Execution:**
  1. Started primary container with `wal_level=replica`, `archive_mode=on`, `archive_command`, and `max_wal_senders=4`.
  2. Executed `pg_basebackup -U postgres -D /tmp/basebackup -Ft -z -Xs`.
  3. Inserted `(1, 'before_pitr')`, ran `SELECT pg_switch_wal()`, captured `target_ts = clock_timestamp()`.
  4. Waited 1.2s, inserted `(2, 'after_pitr')`, ran `SELECT pg_switch_wal()`.
  5. Copied basebackup and WAL archive to host, extracted into recovery container with `recovery.signal` and `recovery_target_time = '<target_ts>'`, `recovery_target_action = 'promote'`.
- **Result:** **PASSED** (`18.03s`). Row `1:before_pitr` recovered; row `2:after_pitr` excluded.

---

## 2. Automated Off-Host Encrypted Backup & Retention Drill

- **Test:** `backend/tests/production/test_sprint_15_ops_and_pitr.py::test_offhost_encrypted_backup_scheduler_and_retention`
- **Assertions Verified:**
  - `run_scheduled_backup(...)` returned `status == "SUCCEEDED"`.
  - Off-host object begins with `BXENC1` magic header.
  - `decrypt_bytes(enc_bytes, enc_key)` + `verify_backup(..., hmac_key=hmac_key)["verified"] is True`.
  - `decrypt_bytes(enc_bytes, "wrong-key")` raises `ValueError` (Encrypt-then-MAC fail-closed).
  - Running 3 backups with `retention_keep=2` pruned older objects to `<= 2` while preserving `last_known_good_key`.
  - `last_backup_age_seconds` metric populated.
- **Result:** **PASSED**.
