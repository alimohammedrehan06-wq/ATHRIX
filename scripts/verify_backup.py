"""Verify an ATHRIX SQLite backup without modifying it. Stdlib only.

Usage:
    python scripts/verify_backup.py backups/athrix-<timestamp>.db
    python scripts/verify_backup.py <backup.db> --expected-schema 5
    python scripts/verify_backup.py <backup.db> --json

Checks, all read-only (the file is opened with SQLite ``mode=ro``):
  * the file exists, is a regular file, and is a readable SQLite db
  * ``PRAGMA integrity_check`` returns ``ok``
  * ``PRAGMA foreign_key_check`` returns no violations
  * ``PRAGMA user_version`` (schema version), optionally compared
    against ``--expected-schema``
  * per-table row counts for every table (so a restore can be
    compared against the live database afterwards)
  * SHA-256 of the file, for recording alongside the backup

This script never writes: it refuses to overwrite anything because
it creates no output file at all. (``--json`` prints to stdout;
redirect it yourself if you want a report file, and choose a new
name rather than overwriting an old report.)

Exit codes: 0 = verified, 1 = verification failed, 2 = usage error.
"""
import hashlib
import json
import sqlite3
import sys
from pathlib import Path


def verify_backup(path, expected_schema=None):
    """Return a result dict; never modifies the file at ``path``."""
    p = Path(path)
    result = {
        "path": str(p),
        "ok": False,
        "integrity": None,
        "foreign_key_violations": None,
        "schema_version": None,
        "expected_schema": expected_schema,
        "tables": {},
        "total_rows": 0,
        "bytes": None,
        "sha256": None,
        "errors": [],
    }
    if not p.exists():
        result["errors"].append(f"file does not exist: {p}")
        return result
    if not p.is_file():
        result["errors"].append(f"not a regular file: {p}")
        return result

    data_hash = hashlib.sha256()
    size = 0
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            data_hash.update(chunk)
            size += len(chunk)
    result["bytes"] = size
    result["sha256"] = data_hash.hexdigest()
    if size == 0:
        result["errors"].append("file is empty (0 bytes)")
        return result

    # Read-only URI open: SQLite cannot modify, checkpoint, or create
    # -wal/-shm sidecars for this connection's writes (there are none).
    uri = p.resolve().as_uri() + "?mode=ro"
    try:
        conn = sqlite3.connect(uri, uri=True)
    except sqlite3.Error as e:
        result["errors"].append(f"cannot open as SQLite database: {e}")
        return result
    try:
        try:
            rows = conn.execute("PRAGMA integrity_check").fetchall()
            result["integrity"] = rows[0][0] if rows else None
            if result["integrity"] != "ok":
                result["errors"].append(
                    "integrity_check failed: "
                    + "; ".join(str(r[0]) for r in rows[:10]))
        except sqlite3.Error as e:
            result["errors"].append(f"integrity_check error: {e}")

        try:
            fk = conn.execute("PRAGMA foreign_key_check").fetchall()
            result["foreign_key_violations"] = len(fk)
            if fk:
                result["errors"].append(
                    f"foreign_key_check found {len(fk)} violation(s)")
        except sqlite3.Error as e:
            result["errors"].append(f"foreign_key_check error: {e}")

        try:
            result["schema_version"] = conn.execute(
                "PRAGMA user_version").fetchone()[0]
        except sqlite3.Error as e:
            result["errors"].append(f"cannot read schema version: {e}")
        if (expected_schema is not None
                and result["schema_version"] != expected_schema):
            result["errors"].append(
                f"schema version {result['schema_version']} "
                f"!= expected {expected_schema}")

        try:
            tables = [r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        except sqlite3.Error as e:
            result["errors"].append(f"cannot list tables: {e}")
            tables = []
        if not tables:
            result["errors"].append("no tables found — not an ATHRIX backup?")
        for table in tables:
            # Table names come from sqlite_master of this file; quote
            # defensively anyway (double any embedded quote).
            quoted = '"' + table.replace('"', '""') + '"'
            try:
                count = conn.execute(
                    f"SELECT COUNT(*) FROM {quoted}").fetchone()[0]
            except sqlite3.Error as e:
                result["errors"].append(f"cannot count {table}: {e}")
                continue
            result["tables"][table] = count
            result["total_rows"] += count
    finally:
        conn.close()

    result["ok"] = not result["errors"]
    return result


def main(argv):
    args = argv[1:]
    expected_schema = None
    as_json = False
    paths = []
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--json":
            as_json = True
        elif a == "--expected-schema":
            i += 1
            if i >= len(args):
                print("Usage: python scripts/verify_backup.py <backup.db> "
                      "[--expected-schema N] [--json]", file=sys.stderr)
                return 2
            try:
                expected_schema = int(args[i])
            except ValueError:
                print("--expected-schema must be an integer",
                      file=sys.stderr)
                return 2
        elif a.startswith("-"):
            print(f"Unknown option: {a}", file=sys.stderr)
            print("Usage: python scripts/verify_backup.py <backup.db> "
                  "[--expected-schema N] [--json]", file=sys.stderr)
            return 2
        else:
            paths.append(a)
        i += 1
    if len(paths) != 1:
        print("Usage: python scripts/verify_backup.py <backup.db> "
              "[--expected-schema N] [--json]", file=sys.stderr)
        return 2

    result = verify_backup(paths[0], expected_schema=expected_schema)
    if as_json:
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        print(f"Backup: {result['path']}")
        print(f"  bytes: {result['bytes']}  sha256: {result['sha256']}")
        print(f"  integrity_check: {result['integrity']}")
        print(f"  foreign_key_violations: "
              f"{result['foreign_key_violations']}")
        print(f"  schema_version: {result['schema_version']}"
              + (f" (expected {expected_schema})"
                 if expected_schema is not None else ""))
        print(f"  tables: {len(result['tables'])}  "
              f"total_rows: {result['total_rows']}")
        for table, count in sorted(result["tables"].items()):
            print(f"    {table}: {count}")
        for err in result["errors"]:
            print(f"  ERROR: {err}", file=sys.stderr)
        print("VERIFIED" if result["ok"] else "VERIFICATION FAILED")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
