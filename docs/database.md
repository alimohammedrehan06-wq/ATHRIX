# Database — complete local SQLite schema

One persistent SQLite file (`ATHRIX_DB_PATH`, default `athrix.db`
in the repo root). No account, no network service, standard library
only. Xano was dropped because it is not mandatory in the hackathon PDF.
SQLite holds structured records only; it is **not** a substitute for
Hindsight semantic memory.

Schema version **8** (`PRAGMA user_version`, recorded in
`schema_migrations`; `SCHEMA_VERSION = 8` in `recallops/stores.py`).
Foreign keys on, WAL journal, busy timeout, `BEGIN IMMEDIATE` writes,
transactions per operation, partial unique indexes backing
idempotency keys. Migrations are additive (v4 formal edition, 16
tables → v5 advanced build, 25 tables → v6 master platform → v7
enterprise expansion → v8 final trust, **49 tables**), so an existing
`athrix.db` upgrades in place. A database newer than the build
supports is refused, never silently downgraded.

## Tables (49)

Core identity and records (v4):

| Table | Purpose |
|---|---|
| `organisations` | Tenant root; v5 adds settings (MFA-required, retention days, SLA targets) |
| `users` | Accounts (PBKDF2 password hashes, unique lower-cased email, role) |
| `sessions` | SHA-256 token hashes only, expiry, device/IP/last-seen for the session list |
| `incidents` | Submitted incidents (logs as one JSON column); v5 adds assignee, priority, workflow state, SLA timestamps, source (`manual`/`webhook`/`scenario`), escalation level |
| `incident_memories` | Confirmed-outcome records + labelled seed stories |
| `notes` | Investigation notes per incident |
| `actions` | Suggested/Attempted/confirmed actions, five outcome states |
| `timeline` | User-visible event history |
| `audit` | Audit trail written in the same transaction; read via the audit viewer |
| `schema_migrations` | Applied schema versions |
| `ml_models` | Pattern-model artifact + training metadata |
| `ml_evaluations` | Held-out metrics + leakage measurements |
| `ml_predictions` | Per-incident advisory predictions (audit) |
| `mfa_challenges` | Single-use, short-lived MFA login challenges |
| `mfa_recovery_codes` | SHA-256 hashes of single-use recovery codes |
| `sso_states` | Single-use, hashed OIDC state/nonce records |

Advanced build (v5, +9):

| Table | Purpose |
|---|---|
| `api_keys` | Organisation API keys: name, prefix/last-4, SHA-256 hash of the secret (never the secret), scopes, expiry, last-used, revoked-at |
| `alert_events` | Webhook deliveries: sender `event_id`, payload hash, incident created/duplicate result — the deduplication record |
| `notifications` | Per-user in-app notifications (assignment, escalation, SLA, outcome, post-mortem, outbox) with read state |
| `saved_views` | Per-user saved filter sets for board/history/search |
| `postmortems` | Post-mortem drafts/published records: incident link, sections, status, publisher, retain reference/outbox link |
| `runbooks` | Runbooks with versioned steps and service scope |
| `runbook_runs` | Each runbook use against an incident, linked to the action and its engineer-confirmed outcome state (raw outcome preserved, incl. `temporary`) |
| `service_dependencies` | Team-declared dependency edges for blast radius |
| `outbox` | Queued Hindsight retains (outcome/post-mortem lessons): payload reference, stable `document_id`, attempts, next-retry, last error, delivered reference |

Master / enterprise / final-trust builds (v6–v8, +24): `autopilot_runs`,
`autopilot_steps`, `backup_records`, `business_profiles`,
`cost_observations`, `demo_runs`, `deployment_assessments`,
`drift_observations`, `gameday_sessions`, `governance_policies`,
`graph_edges`, `integrations`, `knowledge_imports`,
`memory_corrections`, `predictions`, `quality_checks`,
`restore_tests`, `router_decisions`, `security_events`,
`shadow_observations`, `team_notes`, `team_tasks`, `trust_decisions`,
`twin_scenarios`. (25 + 24 = 49; verify against `CREATE TABLE`
statements in `recallops/stores.py` if this list and the code ever
disagree — the code wins.)

Tenant isolation is enforced server-side on every query; another
organisation's record is a 404, never a 403. That includes the new
tables: API keys, webhook events, runbooks, post-mortems,
dependencies and outbox rows are all organisation-scoped, and
notifications/saved views are additionally user-scoped.

## What is deliberately not in SQLite

- Hindsight experience memory (per-organisation bank, server-side
  key). SQLite rows link to it by stable memory key / `document_id`.
  A queued `outbox` row means the lesson is **not yet** in
  Hindsight; the UI must say so.
- Secrets in plain text: passwords are PBKDF2 hashes, session and
  API-key tokens are SHA-256 hashes, MFA secrets are encrypted
  (see `../SECURITY.md`). The database file still deserves
  owner-only permissions and encrypted storage — hashes can be
  attacked offline.

## Backup, verify, restore

```bash
python scripts/backup_db.py            # backups/athrix-<timestamp>.db, verified
python scripts/backup_db.py my.db      # explicit destination (refuses overwrite)
python scripts/verify_backup.py backups/athrix-<timestamp>.db --expected-schema 8
```

`backup_db.py` uses SQLite's online backup API (consistent while the
app runs), refuses to overwrite the live database or an existing
destination without `--force`, makes the backup owner-only where
supported, then verifies it read-only. `verify_backup.py` (stdlib
only, never writes) checks `integrity_check`, `foreign_key_check`,
schema version, and per-table row counts, and prints the SHA-256.
Full restore drill: `deployment.md`. `GET /api/service-status`
reports schema version, table list, integrity check and foreign-key
violations; `GET /api/ready` is the coarse monitor-facing check.

## Pagination

`GET /api/incidents?limit=&offset=&status=` and
`GET /api/memories?limit=&offset=` return
`{items, total, limit, offset, has_more}` (limit capped at 200).
Audit, notifications, search and runbook lists follow the same
shape. `/api/bootstrap` remains the one consolidated read the UI
reuses, but it is **capped** (bounded collections with truncation
reported, not an unbounded full-org dump); exports are likewise
row-capped and admin-gated (see `../SECURITY.md`).
