# Backup & Restore Operations

---

## 1. Implementation

Automated off-host encrypted backup operations are implemented in [backup_scheduler.py](../../backend/app/ops/backup_scheduler.py) and exposed for status inspection via `GET /api/v1/ops/backups/status` in [routes_ops.py](../../backend/app/api/routes_ops.py).

### Encryption Format (`BXENC1`)
- `encrypt_bytes(plaintext, key)` / `decrypt_bytes(ciphertext, key)`
- Header magic: `BXENC1`
- Cipher: HMAC-SHA256-CTR stream encryption paired with Encrypt-then-MAC integrity verification.
- Wrong-key or tampered-ciphertext decryption fails closed with `ValueError`.

### Off-Host Storage & Retention
- `OffHostObjectStoreAdapter`: Uploads encrypted `.enc` backup payloads and `.meta.json` HMAC manifests to an isolated off-host bucket/prefix.
- `BackupSchedulerService.run_scheduled_backup(...)`:
  - Runs logical backup + HMAC manifest generation (`backend/app/ops/backup_restore.py`).
  - Encrypts payload with `BXENC1`.
  - Retries transient upload failures with bounded backoff.
  - Enforces `retention_keep` while **always preserving `last_known_good_key`**.
  - Emits enterprise audit events when `db_audit` is supplied.
  - Updates Prometheus gauges/counters (`last_backup_timestamp`, `last_backup_age_seconds`, failure counters).

---

## 2. Operational Procedures

- **Trigger / Inspect Status:** `GET /api/v1/ops/backups/status` (requires authenticated operator/admin role).
- **Restore & Verify:**
  1. Fetch `.enc` and `.meta.json` from off-host store.
  2. Decrypt `.enc` using `decrypt_bytes(..., encryption_key)`.
  3. Verify integrity via `verify_backup(decrypted_path, hmac_key=...)`.
  4. Restore into clean database using `scripts/restore_drill.py` or `backend/app/ops/backup_restore.py`.
