# PostgreSQL WAL Archiving & Point-in-Time Recovery (PITR) Architecture

---

## 1. Architecture Overview

Sprint 15 upgrades BastionX PostgreSQL 16 durability from periodic logical snapshots to **continuous Write-Ahead Log (WAL) archiving** and **time-targeted Point-in-Time Recovery (PITR)**.

```
[PostgreSQL 16 Primary]
   |-- wal_level = replica
   |-- archive_mode = on
   |-- archive_timeout = 60s
   |-- archive_command -> /var/lib/postgresql/wal_archive/%f (bastionx-wal-archive volume)
   |
   +--> pg_basebackup (-Ft -z -Xs) --> Base Backup Tarballs
   +--> WAL Segments (%f)           --> Continuous Archive
```

### Configuration Artifacts
- [postgresql.pitr.conf](../../deploy/postgres/postgresql.pitr.conf): PostgreSQL 16 WAL archiving configuration (`wal_level = replica`, `archive_mode = on`, `archive_command`, `archive_timeout = 60`, `max_wal_senders = 4`).
- [docker-compose.prod.yml](../../docker-compose.prod.yml): Mounts `bastionx-wal-archive` and passes PostgreSQL WAL flags on startup.
- [pitr_recovery.py](../../scripts/pitr_recovery.py): Operator CLI helper to inspect base backups and generate `postgresql.auto.conf` recovery parameters (`restore_command`, `recovery_target_time`, `recovery_target_action = 'promote'`).

---

## 2. Recovery Workflow

1. **Base Backup:** Capture consistent physical snapshot via `pg_basebackup -U postgres -D /tmp/basebackup -Ft -z -Xs`.
2. **Continuous WAL Capture:** Every transaction commit is written to WAL and archived upon segment switch or `archive_timeout = 60s`.
3. **Target Recovery:**
   - Extract `base.tar.gz` to target `$PGDATA` (`chmod 700`).
   - Extract `pg_wal.tar.gz` to `$PGDATA/pg_wal`.
   - Create `$PGDATA/recovery.signal`.
   - Append `restore_command`, `recovery_target_time`, and `recovery_target_action = 'promote'` to `$PGDATA/postgresql.auto.conf`.
   - Start PostgreSQL; verify pre-target rows exist and post-target rows are excluded.

---

## 3. Verified Drill Evidence

`backend/tests/production/test_sprint_15_ops_and_pitr.py::test_postgres_real_wal_pitr_recovery_docker` executed a real two-container PostgreSQL 16 (`postgres:16-alpine`) PITR drill:
- Wrote `before_pitr`, switched WAL, recorded `target_ts = clock_timestamp()`.
- Slept 1.2s, wrote `after_pitr`, switched WAL.
- Restored base backup + archived WAL into a fresh container up to `target_ts`.
- Verified `1:before_pitr` was recovered and `2:after_pitr` was excluded (**PASSED in 18.03s**).
