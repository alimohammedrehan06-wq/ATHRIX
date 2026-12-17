# Database — complete local SQLite schema

One persistent SQLite file (`PROJECT_K_DB_PATH`, default `project-k.db`
in the repo root). No account, no network service, standard library
only. Xano was dropped because it is not mandatory in the hackathon PDF.
SQLite holds structured records only; it is **not** a substitute for
Hindsight semantic memory.

Schema version **2** (`PRAGMA user_version`, recorded in
`schema_migrations`). Foreign keys on, WAL journal, busy timeout,
`BEGIN IMMEDIATE` writes, transactions per operation, partial unique
indexes backing idempotency keys.

## Tables (13)

| Table | Purpose |
|---|---|
| `organisations` | Tenant root |
| `users` | Accounts (PBKDF2 password hashes, unique lower-cased email) |
| `sessions` | SHA-256 token hashes only, 7-day expiry |
| `incidents` | Submitted incidents (logs as one JSON column) |
| `incident_memories` | Confirmed-outcome records + labelled seed stories |
| `notes` | Investigation notes per incident |
| `actions` | Suggested/Attempted/confirmed actions, five outcome states |
| `timeline` | User-visible event history |
| `audit` | Audit trail written in the same transaction |
| `schema_migrations` | Applied schema versions |
| `ml_models` | Pattern-model artifact + training metadata |
| `ml_evaluations` | Held-out metrics + leakage measurements |
| `ml_predictions` | Per-incident advisory predictions (audit) |

Tenant isolation is enforced server-side on every query; another
organisation's record is a 404, never a 403.

## Backup

```bash
python scripts/backup_db.py            # backups/project-k-<timestamp>.db
python scripts/backup_db.py my.db      # explicit destination
```

Uses SQLite's online backup API (consistent while the app runs) and
refuses to overwrite the live database file. `GET /api/service-status`
reports schema version, table list, integrity check and foreign-key
violations.

## Pagination

`GET /api/incidents?limit=&offset=&status=` and
`GET /api/memories?limit=&offset=` return
`{items, total, limit, offset, has_more}` (limit capped at 200).
`/api/bootstrap` remains the one consolidated read the UI reuses.
