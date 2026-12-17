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

from recallops.stores import SQLiteStore  # noqa: E402


def main(argv):
    if len(argv) > 1:
        dest = argv[1]
    else:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        dest = f"backups/project-k-{stamp}.db"
    result = SQLiteStore().backup_to(dest)
    print(f"Backup written: {result['backup_path']} ({result['bytes']} bytes)")


if __name__ == "__main__":
    main(sys.argv)
