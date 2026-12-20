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
inspection. Use --encrypt with ATHRIX_BACKUP_PASSPHRASE (12+ chars,
env only) for an encrypted backup; otherwise store on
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
    flags = {"--force", "--no-verify", "--encrypt"}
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
    if "--encrypt" in argv:
        from recallops.backup_crypto import encrypt_backup
        passphrase = os.getenv("ATHRIX_BACKUP_PASSPHRASE", "")
        try:
            blob = encrypt_backup(Path(backup_path).read_bytes(),
                                  passphrase)
        except ValueError as e:
            print(f"Backup encryption failed: {e}", file=sys.stderr)
            return 1
        enc_path = backup_path + ".enc"
        fd = os.open(enc_path, os.O_CREAT | os.O_WRONLY
                     | os.O_TRUNC, 0o600)
        try:
            os.write(fd, blob)
        finally:
            os.close(fd)
        os.remove(backup_path)  # plaintext copy must not remain
        print(f"Encrypted backup written: {enc_path} "
              f"({len(blob)} bytes). Plaintext removed. Decrypt: "
              "python scripts/decrypt_backup.py "
              f"{enc_path} <out.db>")
        return 0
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
