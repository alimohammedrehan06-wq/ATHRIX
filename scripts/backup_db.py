"""Back up the local PROJECT-K SQLite database safely.

Usage:  python scripts/backup_db.py [destination.db]
Default destination: backups/project-k-YYYYMMDD-HHMMSS.db in the repo root.
Uses SQLite's online backup API, so it is consistent even while the app
runs. Never overwrites the live database file.
"""
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from recallops.stores import SQLiteStore, StoreError  # noqa: E402


def main(argv):
    args = [a for a in argv[1:] if a != "--force"]
    if len(args) > 1 or any(a.startswith("-") for a in args):
        print("Usage: python scripts/backup_db.py [destination.db] "
              "[--force]", file=sys.stderr)
        return 2
    if args:
        dest = args[0]
    else:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
        dest = f"backups/project-k-{stamp}.db"
    try:
        result = SQLiteStore().backup_to(dest, force="--force" in argv)
    except StoreError as e:
        print(f"Backup failed: {e}", file=sys.stderr)
        return 1
    print(f"Backup written: {result['backup_path']} "
          f"({result['bytes']} bytes, integrity {result['integrity']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
