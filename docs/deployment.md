# Running and (optional) hosting ATHRIX

> ATHRIX — AI-Powered Self-Learning Incident Intelligence Agent. Team: Dasari Sumith (Team Leader), Mohammad Rehan Ali, G. Sree Satvik Reddy. Codename/package: RecallOps/`recallops`. Persistent local SQLite for structured records (no account needed locally); live Hindsight verification reported PASSED 2026-12-17 on Rehan's laptop (`../evidence/hindsight-live-2026-12-17.md`); no live Groq verification claimed; `MEMORY_MODE=mock` is bannered TF-IDF (NOT Hindsight), simulated is labelled, configured ≠ verified. See `../HANDOFF_REPORT.md`.

**Nothing has been deployed, and no live URL exists.** The primary,
rehearsed path is a **local laptop demo**. Hosting is optional and
untested; do not claim a deployment until one is actually done and
re-checked end to end.

## Primary: local laptop demo

```bash
unzip athrix-formal.zip
cd athrix-formal
./run.sh        # http://127.0.0.1:8000   (Windows: run.bat)
```

Sign up a fresh organisation (optional 78 simulated seed stories). No
account, database service or key is needed to run locally in bannered
mock-memory mode. Structured records persist in SQLite at
`ATHRIX_DB_PATH` (default `athrix.db` in the repo root), so
accounts, incidents, outcomes and audit history survive an app restart.

- **Backup:** use `python -m scripts.backup_db` (online backup,
  owner-only `0600`, integrity-checked) and store the copy on encrypted
  media — backups are not encrypted by the app. Do not hand-copy the
  live database while the app is running.
- **Reset safely:** stop the app first, then delete or move
  `athrix.db`. The next start creates a fresh empty database; sign
  up again. Never delete/move it while the app is running, and never
  commit `athrix.db`, a backup of it, or `.env` to GitHub — the
  database holds password hashes and hashed session tokens.
- For real memory, put the app's own Hindsight key in `.env` (see
  `setup-keys.md`) and run the verification script first. Mock TF-IDF
  is NOT Hindsight.

## Optional hosted demo (untested, generic)

Only on a host that gives the app a **persistent disk** for the SQLite
file — a Render/Railway-style service with a mounted volume, or any
ordinary server/VPS. This has **not** been tested or deployed by the
team; treat these as generic steps, not a proven recipe:

1. Push this repo to GitHub (check `.env` and `*.db` are gitignored and
   no secret is in history). GitHub is for code submission either way.
2. Create a Python web service from the repo, install
   `requirements.txt`, and start the FastAPI app (`app.py` at the repo
   root) on the port the host provides.
3. Attach a persistent volume and set `ATHRIX_DB_PATH` to a file on
   that volume (not in the code directory). Without this, records are
   lost on redeploy/restart.
4. Set env vars server-side only: `MEMORY_MODE`, the Hindsight vars,
   and optional Groq vars if deliberately enabled (`setup-keys.md`).
   Never put a key in `dist/`, git, slides or chat.
5. **HTTPS only** (reverse proxy + TLS), set `ATHRIX_ENV=production`
   (disables API docs, forces Secure cookies + HSTS), and close signup
   with `ATHRIX_ALLOW_SIGNUP=0` once accounts exist — open signup
   plus Hindsight/Groq keys is a credit-burning abuse path. Full
   checklist: `../SECURITY.md`.
6. Deploy, then sign up a fresh organisation on the live URL, run the
   full demo, restart the service, and confirm the records are still
   there. Only after that does a live URL exist to put in the docs.

**Windows installer / GitHub Releases: not available.** There is no
verified `Setup.exe` and no GitHub Releases download for this build;
do not promise either. The supported paths are the local zip/repo run
above and the optional hosted path. If an installer is ever produced,
it must be built, installed on a clean Windows machine, and confirmed
to open the new version (closing/replacing any old running copy)
before any doc claims it exists.

Hosted defaults are **fail-closed**: production mode must be opted
into explicitly (`ATHRIX_ENV=production`) behind an HTTPS reverse
proxy; signup, SSO, the optional LLM and cross-company sharing are
off/closed unless deliberately enabled, and status endpoints disclose
configured/not-configured only — never secret values or tenant data.
Trust forwarded proxy headers only from your own proxy; never expose
the app port directly to the internet and call the proxy optional.

Limits to say plainly: one SQLite file means one app instance — do not
scale to multiple instances/replicas sharing it, and expect demo-scale
concurrency, not production load. Back up the database file before the
demo. No Postgres / `DATABASE_URL` support is implemented; do not
claim it.

## Warning: Vercel

Do **not** deploy this app to Vercel (or any serverless host with an
ephemeral/read-only filesystem) and claim the SQLite data persists: the
filesystem does not survive, so `athrix.db` would be lost or
inconsistent between invocations. SQLite persistence on Vercel is not
supported by this design. If a public URL is required, use a
persistent-disk host as above, or demo locally if the organisers allow
it (`organiser-questions.md`).

## Backup, verify, restore drill (advanced build)

Backups are not encrypted by the app — put them on encrypted media
(BitLocker/FileVault/LUKS) with owner-only permissions, and treat
them like the live database (they contain password/session/API-key
hashes). Rehearse this drill before demo day and before any real
deployment; record date, backup file, SHA-256, and result.

```bash
# 1. Back up (online backup API; safe while the app runs; refuses
#    to overwrite an existing destination; verifies afterwards)
python scripts/backup_db.py
#    -> backups/athrix-<timestamp>.db
#    Verified: integrity ok, schema v8, 49 tables, N rows, sha256 …

# 2. Verify independently (read-only, stdlib only, never writes)
python scripts/verify_backup.py backups/athrix-<timestamp>.db --expected-schema 8
```

Restore drill (do this on a copy, not over your only database):

1. Stop the app. Verify the backup as above; note its table counts
   and SHA-256.
2. Move the current database aside — do not delete it:
   `mv athrix.db athrix.db.pre-restore-<date>` (also move
   `athrix.db-wal`/`athrix.db-shm` if present).
3. Copy the backup into place: `cp backups/athrix-<timestamp>.db
   athrix.db`, then owner-only permissions (`chmod 600 athrix.db`;
   Windows: restrict the ACL to your user).
4. Start the app. Check `GET /api/ready` (ready, schema v8)
   and `GET /api/service-status` (integrity ok, 49 tables), sign
   in, and spot-check: organisation, a known incident, Memory
   Centre, audit viewer, outbox depth. Compare counts with step 1.
5. If anything is wrong, stop the app and put the pre-restore file
   back. Only delete `athrix.db.pre-restore-<date>` once the
   restored database has run cleanly — and remember it contains
   the same hashes as a backup, so protect or securely delete it.
6. Restoring SQLite does not restore or delete Hindsight memory:
   the per-organisation bank is provider-side. Queued outbox rows
   in the restored database will retry their retains (stable
   `document_id` upsert, no duplicates); check
   `GET /api/memory/outbox` after a restore.

## Readiness and graceful degradation

- `GET /api/health` = liveness (cheap). `GET /api/ready` =
  database reachable + schema current + coarse outbox depth, for
  load balancers/monitors. Neither probes Hindsight per call, and
  neither claims mock memory is Hindsight.
- If Hindsight is down, confirmed outcomes and published
  post-mortems are saved locally and their retains queue in the
  memory outbox with bounded retry (see `hindsight-use.md`). The
  app degrades loudly — "retain queued", notifications on
  exhaustion, manual retry — it does not fake learning, and it is
  not highly available: one SQLite file, one instance, no
  "never crashes" claim.
