"""
CLI wrapper for BastionX PostgreSQL Backup, Verification, and Restore.
Usage:
  python -m scripts.backup_restore backup --out ./backups
  python -m scripts.backup_restore verify --file ./backups/bastionx-backup-....json.gz
  python -m scripts.backup_restore restore --file ./backups/bastionx-backup-....json.gz --target-url postgresql+psycopg2://...
"""

import argparse
import json
import os

from sqlalchemy import create_engine

from backend.app.ops.backup_restore import create_backup, restore_backup, verify_backup
from backend.db.postgres import engine as default_engine


def main() -> None:
    parser = argparse.ArgumentParser(description="BastionX Database Backup & DR CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_bkp = sub.add_parser("backup")
    p_bkp.add_argument("--out", default="./backups")
    p_bkp.add_argument("--keep", type=int, default=10)

    p_ver = sub.add_parser("verify")
    p_ver.add_argument("--file", required=True)

    p_res = sub.add_parser("restore")
    p_res.add_argument("--file", required=True)
    p_res.add_argument("--target-url", required=True)

    args = parser.parse_args()
    hmac_key = os.getenv("BASTIONX_BACKUP_HMAC_KEY") or None

    if args.cmd == "backup":
        res = create_backup(default_engine, args.out, hmac_key=hmac_key, retention_keep=args.keep)
        print(json.dumps(res, indent=2))
    elif args.cmd == "verify":
        res = verify_backup(args.file, hmac_key=hmac_key)
        print(json.dumps({"verified": res["verified"], "meta": res["meta"]}, indent=2))
    elif args.cmd == "restore":
        target = create_engine(args.target_url)
        res = restore_backup(target, args.file, hmac_key=hmac_key)
        print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
