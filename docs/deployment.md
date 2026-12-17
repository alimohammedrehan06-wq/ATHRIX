# Running and (optional) hosting PROJECT-K

> PROJECT-K — AI-Powered Self-Learning Incident Intelligence Agent. Team: Dasari Sumith (Team Leader), Mohammad Rehan Ali, G. Sree Satvik Reddy. Codename/package: RecallOps/`recallops`. Persistent local SQLite for structured records (no account needed locally); no live Hindsight/Groq call from the app yet; `MEMORY_MODE=mock` is bannered TF-IDF (NOT Hindsight), simulated is labelled, configured ≠ verified. See `../HANDOFF_REPORT.md`.

**Nothing has been deployed, and no live URL exists.** The primary,
rehearsed path is a **local laptop demo**. Hosting is optional and
untested; do not claim a deployment until one is actually done and
re-checked end to end.

## Primary: local laptop demo

```bash
unzip project-k-formal.zip
cd project-k-formal
./run.sh        # http://127.0.0.1:8000   (Windows: run.bat)
```

Sign up a fresh organisation (optional 78 simulated seed stories). No
account, database service or key is needed to run locally in bannered
mock-memory mode. Structured records persist in SQLite at
`PROJECT_K_DB_PATH` (default `project-k.db` in the repo root), so
accounts, incidents, outcomes and audit history survive an app restart.

- **Backup:** use `python -m scripts.backup_db` (online backup,
  owner-only `0600`, integrity-checked) and store the copy on encrypted
  media — backups are not encrypted by the app. Do not hand-copy the
  live database while the app is running.
- **Reset safely:** stop the app first, then delete or move
  `project-k.db`. The next start creates a fresh empty database; sign
  up again. Never delete/move it while the app is running, and never
  commit `project-k.db`, a backup of it, or `.env` to GitHub — the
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
3. Attach a persistent volume and set `PROJECT_K_DB_PATH` to a file on
   that volume (not in the code directory). Without this, records are
   lost on redeploy/restart.
4. Set env vars server-side only: `MEMORY_MODE`, the Hindsight vars,
   and optional Groq vars if deliberately enabled (`setup-keys.md`).
   Never put a key in `dist/`, git, slides or chat.
5. **HTTPS only** (reverse proxy + TLS), set `PROJECT_K_ENV=production`
   (disables API docs, forces Secure cookies + HSTS), and close signup
   with `PROJECT_K_ALLOW_SIGNUP=0` once accounts exist — open signup
   plus Hindsight/Groq keys is a credit-burning abuse path. Full
   checklist: `../SECURITY.md`.
6. Deploy, then sign up a fresh organisation on the live URL, run the
   full demo, restart the service, and confirm the records are still
   there. Only after that does a live URL exist to put in the docs.

Limits to say plainly: one SQLite file means one app instance — do not
scale to multiple instances/replicas sharing it, and expect demo-scale
concurrency, not production load. Back up the database file before the
demo. No Postgres / `DATABASE_URL` support is implemented; do not
claim it.

## Warning: Vercel

Do **not** deploy this app to Vercel (or any serverless host with an
ephemeral/read-only filesystem) and claim the SQLite data persists: the
filesystem does not survive, so `project-k.db` would be lost or
inconsistent between invocations. SQLite persistence on Vercel is not
supported by this design. If a public URL is required, use a
persistent-disk host as above, or demo locally if the organisers allow
it (`organiser-questions.md`).
