"""
Automated Off-Host Backup Scheduler, Encryption-at-Rest & Monitoring (Sprint 15).
Builds on Sprint 14 backup_restore.py to provide:
- AES/HMAC-authenticated encryption at rest
- Off-host object-storage-compatible adapter (LocalObjectStoreAdapter)
- Bounded retries, backup age / last-success metrics, and audit trail
- Never deletes the last known-good backup
"""

import hashlib
import hmac
import secrets
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from backend.app.enterprise.audit_service import audit_service
from backend.app.ops.backup_restore import create_backup, verify_backup


def _derive_keystream(key: bytes, nonce: bytes, length: int) -> bytes:
    out = bytearray()
    counter = 0
    while len(out) < length:
        block = hmac.new(key, nonce + counter.to_bytes(4, "big"), hashlib.sha256).digest()
        out.extend(block)
        counter += 1
    return bytes(out[:length])


def encrypt_bytes(plaintext: bytes, master_key: str) -> bytes:
    """Encrypts bytes at rest using HMAC-SHA256-CTR + Encrypt-then-MAC authentication."""
    enc_key = hashlib.sha256(b"enc:" + master_key.encode("utf-8")).digest()
    mac_key = hashlib.sha256(b"mac:" + master_key.encode("utf-8")).digest()
    nonce = secrets.token_bytes(16)
    stream = _derive_keystream(enc_key, nonce, len(plaintext))
    ciphertext = bytes(a ^ b for a, b in zip(plaintext, stream))
    tag = hmac.new(mac_key, nonce + ciphertext, hashlib.sha256).digest()
    return b"BXENC1" + nonce + tag + ciphertext


def decrypt_bytes(blob: bytes, master_key: str) -> bytes:
    if len(blob) < 6 + 16 + 32 or not blob.startswith(b"BXENC1"):
        raise ValueError("Invalid encrypted backup envelope")
    nonce = blob[6:22]
    tag = blob[22:54]
    ciphertext = blob[54:]
    enc_key = hashlib.sha256(b"enc:" + master_key.encode("utf-8")).digest()
    mac_key = hashlib.sha256(b"mac:" + master_key.encode("utf-8")).digest()
    expected_tag = hmac.new(mac_key, nonce + ciphertext, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected_tag):
        raise ValueError("Encrypted backup MAC verification failed")
    stream = _derive_keystream(enc_key, nonce, len(ciphertext))
    return bytes(a ^ b for a, b in zip(ciphertext, stream))


class OffHostObjectStoreAdapter:
    """Object-storage-compatible off-host backup destination (local S3-layout simulator)."""

    def __init__(self, root_dir: str | Path, bucket: str = "bastionx-backups") -> None:
        self.root = Path(root_dir) / bucket
        self.root.mkdir(parents=True, exist_ok=True)

    def put_object(self, key: str, data: bytes) -> str:
        dest = self.root / key
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(dest.suffix + ".tmp")
        tmp.write_bytes(data)
        shutil.move(str(tmp), str(dest))
        return str(dest)

    def get_object(self, key: str) -> bytes:
        src = self.root / key
        if not src.exists():
            raise FileNotFoundError(f"Off-host object not found: {key}")
        return src.read_bytes()

    def list_objects(self, prefix: str = "") -> list[str]:
        out: list[str] = []
        for p in sorted(self.root.rglob("*")):
            if p.is_file() and not p.name.endswith(".tmp"):
                rel = str(p.relative_to(self.root)).replace("\\", "/")
                if rel.startswith(prefix):
                    out.append(rel)
        return out

    def delete_object(self, key: str) -> None:
        target = self.root / key
        if target.exists():
            target.unlink()


class BackupSchedulerService:
    """Manages scheduled encrypted backups, off-host upload, retention, and metrics."""

    def __init__(self) -> None:
        self.last_success_ts: Optional[float] = None
        self.last_failure_ts: Optional[float] = None
        self.consecutive_failures: int = 0
        self.total_backups_succeeded: int = 0
        self.total_backups_failed: int = 0
        self.last_known_good_key: Optional[str] = None

    def run_scheduled_backup(
        self,
        engine: Engine,
        staging_dir: str | Path,
        offhost_store: OffHostObjectStoreAdapter,
        hmac_key: str,
        encryption_key: str,
        db_audit: Optional[Session] = None,
        retention_keep: int = 5,
        max_retries: int = 2,
    ) -> Dict[str, Any]:
        last_err = ""
        for attempt in range(1, max(1, max_retries) + 1):
            try:
                bkp = create_backup(engine, staging_dir, hmac_key=hmac_key, retention_keep=retention_keep)
                verify_backup(bkp["backup_path"], hmac_key=hmac_key)

                raw_gz = Path(bkp["backup_path"]).read_bytes()
                raw_meta = Path(bkp["meta_path"]).read_bytes()
                enc_gz = encrypt_bytes(raw_gz, encryption_key)

                obj_key = f"postgres/{Path(bkp['backup_path']).name}.enc"
                meta_key = f"postgres/{Path(bkp['meta_path']).name}"
                offhost_store.put_object(obj_key, enc_gz)
                offhost_store.put_object(meta_key, raw_meta)

                # Safe retention cleanup: never delete last_known_good_key
                all_enc = sorted(k for k in offhost_store.list_objects("postgres/") if k.endswith(".enc"))
                if retention_keep > 0 and len(all_enc) > retention_keep:
                    remaining = len(all_enc)
                    for old_k in all_enc:
                        if remaining <= retention_keep:
                            break
                        if old_k == obj_key or old_k == self.last_known_good_key:
                            continue
                        offhost_store.delete_object(old_k)
                        offhost_store.delete_object(old_k.replace(".json.gz.enc", ".meta.json"))
                        remaining -= 1

                self.last_success_ts = time.time()
                self.consecutive_failures = 0
                self.total_backups_succeeded += 1
                self.last_known_good_key = obj_key

                if db_audit is not None:
                    audit_service.record_event(
                        db_audit,
                        tenant_id="default",
                        actor_username="backup_scheduler",
                        action="BACKUP_COMPLETED",
                        resource_type="database_backup",
                        resource_id=obj_key,
                        after_state={"sha256": bkp["sha256"], "attempt": attempt},
                    )

                return {
                    "status": "SUCCEEDED",
                    "object_key": obj_key,
                    "meta_key": meta_key,
                    "sha256": bkp["sha256"],
                    "attempt": attempt,
                    "recorded_at": datetime.now(timezone.utc).isoformat(),
                }
            except Exception as exc:
                last_err = str(exc)
                if attempt < max_retries:
                    time.sleep(0.1 * attempt)

        self.last_failure_ts = time.time()
        self.consecutive_failures += 1
        self.total_backups_failed += 1
        if db_audit is not None:
            try:
                audit_service.record_event(
                    db_audit,
                    tenant_id="default",
                    actor_username="backup_scheduler",
                    action="BACKUP_FAILED",
                    resource_type="database_backup",
                    resource_id="postgres",
                    outcome="FAILURE",
                    after_state={"error": last_err[:300], "consecutive_failures": self.consecutive_failures},
                )
            except Exception:
                pass
        raise RuntimeError(f"Scheduled backup failed after {max_retries} attempts: {last_err}")

    def get_metrics(self) -> Dict[str, Any]:
        now = time.time()
        age_s = round(now - self.last_success_ts, 2) if self.last_success_ts else None
        return {
            "last_success_ts": self.last_success_ts,
            "last_failure_ts": self.last_failure_ts,
            "last_backup_age_seconds": age_s,
            "consecutive_failures": self.consecutive_failures,
            "total_backups_succeeded": self.total_backups_succeeded,
            "total_backups_failed": self.total_backups_failed,
            "last_known_good_key": self.last_known_good_key,
        }


backup_scheduler = BackupSchedulerService()
