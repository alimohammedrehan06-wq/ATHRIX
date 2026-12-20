"""Decrypt an ATHRIX encrypted backup (SEC-12).

Usage: ATHRIX_BACKUP_PASSPHRASE=... python scripts/decrypt_backup.py \
    backup.db.enc restored.db [--force]
Passphrase comes from the environment only, never argv. The MAC is
verified before plaintext is written; output is 0600.
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from recallops.backup_crypto import decrypt_backup  # noqa: E402


def main(argv):
    args = [a for a in argv[1:] if a != "--force"]
    if len(args) != 2:
        print("Usage: python scripts/decrypt_backup.py "
              "<backup.db.enc> <out.db> [--force]", file=sys.stderr)
        return 2
    src, dest = args
    if Path(dest).exists() and "--force" not in argv:
        print(f"Refusing to overwrite {dest} (use --force)",
              file=sys.stderr)
        return 1
    try:
        data = decrypt_backup(Path(src).read_bytes(),
                              os.getenv("ATHRIX_BACKUP_PASSPHRASE",
                                        ""))
    except (ValueError, OSError) as e:
        print(f"Decrypt failed: {e}", file=sys.stderr)
        return 1
    fd = os.open(dest, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600)
    try:
        os.write(fd, data)
    finally:
        os.close(fd)
    print(f"Decrypted backup written: {dest} ({len(data)} bytes). "
          "Verify: python scripts/verify_backup.py " + dest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
