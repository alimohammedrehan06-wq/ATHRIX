"""Back up the local ATHRIX SQLite database safely.

Usage:  python scripts/backup_db.py [destination.db] [--force] [--no-verify]
Default destination: backups/athrix-YYYYMMDD-HHMMSS.db in the repo root.
Uses SQLite's online backup API, so it is consistent even while the app
runs. Never overwrites the live database file, and refuses to overwrite
an existing destination unless --force is given.

After writing, the backup is verified read-only (integrity_check,
foreign_key_check, schema version, per-table row counts, SHA-256) via
scripts/verify_backup.py, and the backup file is made owner-only
(0600) where the platform supports it. A backup that fails
verification is reported as a failure (exit 1) and left in place for
inspection. Backups are not encrypted by the app: store them on
encrypted media. Restore drill: docs/deployment.md.
"""
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from recallops.stores import SQLiteStore, StoreError  # noqa: E402
from verify_backup import verify_backup  # noqa: E402


def main(argv):
    flags = {"--force", "--no-verify"}
    args = [a for a in argv[1:] if a not in flags]
    if len(args) > 1 or any(a.startswith("-") for a in args):
        print("Usage: python scripts/backup_db.py [destination.db] "
              "[--force] [--no-verify]", file=sys.stderr)
        return 2
    if args:
        dest = args[0]
    else:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
        dest = f"backups/athrix-{stamp}.db"
    if Path(dest).exists() and "--force" not in argv:
        print(f"Backup failed: destination already exists: {dest} "
              "(use --force to overwrite it, or pick a new name)",
              file=sys.stderr)
        return 1
    try:
        result = SQLiteStore().backup_to(dest, force="--force" in argv)
    except StoreError as e:
        print(f"Backup failed: {e}", file=sys.stderr)
        return 1
    backup_path = result["backup_path"]
    try:
        os.chmod(backup_path, 0o600)
    except OSError:
        pass  # e.g. Windows: rely on NTFS ACLs, see SECURITY.md
    print(f"Backup written: {backup_path} "
          f"({result['bytes']} bytes, integrity {result['integrity']})")
    if "--no-verify" in argv:
        print("Verification skipped (--no-verify). Verify before you "
              "rely on this backup: python scripts/verify_backup.py "
              f"{backup_path}")
        return 0
    check = verify_backup(backup_path)
    if not check["ok"]:
        for err in check["errors"]:
            print(f"Backup verification FAILED: {err}", file=sys.stderr)
        print("The file was left in place for inspection; do not rely "
              "on it as a backup.", file=sys.stderr)
        return 1
    print(f"Verified: integrity {check['integrity']}, "
          f"schema v{check['schema_version']}, "
          f"{len(check['tables'])} tables, {check['total_rows']} rows, "
          f"sha256 {check['sha256']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
