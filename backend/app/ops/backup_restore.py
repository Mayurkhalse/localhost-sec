"""
PostgreSQL Backup, Integrity Verification & Disaster Recovery Engine (Sprint 14).
Produces compressed, checksummed (SHA-256 + optional HMAC-SHA256) backups of all
authoritative BastionX tables and schema_migrations, enforces retention, verifies
backup integrity, and restores atomically into a clean target database.
"""

import gzip
import hashlib
import hmac
import json
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional

from sqlalchemy import DateTime, Uuid, text
from sqlalchemy.engine import Engine

from backend.db.postgres import Base


def _encode_value(val: Any) -> Any:
    if isinstance(val, uuid.UUID):
        return {"__type__": "uuid", "value": str(val)}
    if isinstance(val, datetime):
        return {"__type__": "datetime", "value": val.isoformat()}
    if isinstance(val, Decimal):
        return {"__type__": "decimal", "value": str(val)}
    return val


def _decode_value(val: Any, col_type: Any = None) -> Any:
    if isinstance(val, dict) and "__type__" in val:
        t = val["__type__"]
        if t == "uuid":
            return uuid.UUID(val["value"])
        if t == "datetime":
            return datetime.fromisoformat(val["value"])
        if t == "decimal":
            return Decimal(val["value"])
    if isinstance(val, str) and isinstance(col_type, Uuid):
        return uuid.UUID(val)
    if isinstance(val, str) and isinstance(col_type, DateTime):
        return datetime.fromisoformat(val)
    return val


def create_backup(
    engine: Engine,
    output_dir: str | Path,
    hmac_key: Optional[str] = None,
    retention_keep: int = 10,
) -> Dict[str, Any]:
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    uid = uuid.uuid4().hex[:6]
    backup_file = out_dir / f"bastionx-backup-{ts}-{uid}.json.gz"
    meta_file = out_dir / f"bastionx-backup-{ts}-{uid}.meta.json"

    tables_data: Dict[str, List[Dict[str, Any]]] = {}
    counts: Dict[str, int] = {}

    with engine.connect() as conn:
        # Capture schema_migrations if present
        try:
            sm_rows = conn.execute(text("SELECT version, description, applied_at FROM schema_migrations")).fetchall()
            tables_data["schema_migrations"] = [
                {"version": r[0], "description": r[1], "applied_at": r[2]} for r in sm_rows
            ]
            counts["schema_migrations"] = len(sm_rows)
        except Exception:
            tables_data["schema_migrations"] = []
            counts["schema_migrations"] = 0

        for table in Base.metadata.sorted_tables:
            rows = conn.execute(table.select()).mappings().all()
            encoded_rows = [{k: _encode_value(v) for k, v in dict(r).items()} for r in rows]
            tables_data[table.name] = encoded_rows
            counts[table.name] = len(encoded_rows)

    raw_bytes = json.dumps(
        {
            "format_version": "1.0",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "dialect": engine.dialect.name,
            "tables": tables_data,
        },
        separators=(",", ":"),
    ).encode("utf-8")

    compressed = gzip.compress(raw_bytes, compresslevel=6)
    backup_file.write_bytes(compressed)

    sha256 = hashlib.sha256(compressed).hexdigest()
    meta: Dict[str, Any] = {
        "backup_file": backup_file.name,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "size_bytes": len(compressed),
        "sha256": sha256,
        "table_counts": counts,
    }
    if hmac_key:
        meta["hmac_sha256"] = hmac.new(hmac_key.encode("utf-8"), compressed, hashlib.sha256).hexdigest()

    meta_file.write_text(json.dumps(meta, indent=2), encoding="utf-8")

    # Enforce retention policy (oldest mtime first; never delete the newly created backup)
    backups = sorted(out_dir.glob("bastionx-backup-*.json.gz"), key=lambda p: (p.stat().st_mtime_ns, p.name))
    if retention_keep > 0 and len(backups) > retention_keep:
        remaining = len(backups)
        for old in backups:
            if remaining <= retention_keep:
                break
            if old == backup_file:
                continue
            old.unlink(missing_ok=True)
            old_meta = out_dir / old.name.replace(".json.gz", ".meta.json")
            old_meta.unlink(missing_ok=True)
            remaining -= 1

    return {"backup_path": str(backup_file), "meta_path": str(meta_file), **meta}


def verify_backup(backup_path: str | Path, hmac_key: Optional[str] = None) -> Dict[str, Any]:
    bpath = Path(backup_path)
    if not bpath.exists():
        raise FileNotFoundError(f"Backup file not found: {bpath}")
    mpath = bpath.parent / bpath.name.replace(".json.gz", ".meta.json")
    if not mpath.exists():
        raise FileNotFoundError(f"Metadata file not found: {mpath}")

    meta = json.loads(mpath.read_text(encoding="utf-8"))
    compressed = bpath.read_bytes()
    actual_sha = hashlib.sha256(compressed).hexdigest()
    if actual_sha != meta.get("sha256"):
        raise ValueError("Backup SHA-256 integrity verification failed")

    if hmac_key:
        expected_hmac = meta.get("hmac_sha256")
        if not expected_hmac:
            raise ValueError("Backup metadata missing HMAC signature")
        actual_hmac = hmac.new(hmac_key.encode("utf-8"), compressed, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(actual_hmac, expected_hmac):
            raise ValueError("Backup HMAC signature verification failed")

    payload = json.loads(gzip.decompress(compressed).decode("utf-8"))
    if "tables" not in payload or not isinstance(payload["tables"], dict):
        raise ValueError("Invalid backup payload format")
    return {"verified": True, "meta": meta, "payload": payload}


def restore_backup(
    target_engine: Engine,
    backup_path: str | Path,
    hmac_key: Optional[str] = None,
) -> Dict[str, Any]:
    verified = verify_backup(backup_path, hmac_key=hmac_key)
    tables_data: Dict[str, List[Dict[str, Any]]] = verified["payload"]["tables"]

    Base.metadata.create_all(bind=target_engine)
    restored_counts: Dict[str, int] = {}

    with target_engine.begin() as conn:
        conn.execute(
            text(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version VARCHAR(128) PRIMARY KEY,
                    description TEXT NOT NULL,
                    applied_at VARCHAR(64) NOT NULL
                )
                """
            )
        )
        # Clear target tables in reverse dependency order for clean restore
        for table in reversed(Base.metadata.sorted_tables):
            conn.execute(table.delete())
        conn.execute(text("DELETE FROM schema_migrations"))

        sm_rows = tables_data.get("schema_migrations", [])
        for row in sm_rows:
            conn.execute(
                text("INSERT INTO schema_migrations (version, description, applied_at) VALUES (:v, :d, :ts)"),
                {"v": row["version"], "d": row["description"], "ts": row["applied_at"]},
            )
        restored_counts["schema_migrations"] = len(sm_rows)

        for table in Base.metadata.sorted_tables:
            raw_rows = tables_data.get(table.name, [])
            if not raw_rows:
                restored_counts[table.name] = 0
                continue
            decoded_rows = []
            for r in raw_rows:
                decoded_rows.append(
                    {k: _decode_value(v, table.c[k].type if k in table.c else None) for k, v in r.items()}
                )
            conn.execute(table.insert(), decoded_rows)
            restored_counts[table.name] = len(decoded_rows)

    return {"restored": True, "restored_counts": restored_counts}
