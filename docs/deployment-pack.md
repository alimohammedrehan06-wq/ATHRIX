# ATHRIX deployment pack

> **Status: deployment-ready configuration, NOT yet deployed.** No live
> URL exists until someone runs one of these paths end to end and
> re-checks it (sign up → restart → records still there). ATHRIX is a
> human-in-the-loop incident intelligence agent: it recommends and
> warns from memory of which fixes worked; the engineer decides,
> applies and verifies. Nothing here changes that.
>
> Companion docs: `deployment.md` (local demo, backup/restore drill),
> `sso-live-tenant-guide.md`, `../SECURITY.md`, `setup-keys.md`.

## The one rule that decides everything: SQLite persistence

ATHRIX stores structured records in **one SQLite file**
(`ATHRIX_DB_PATH`, default `athrix.db`). Therefore, on any host:

1. **Persistent volume required.** The DB file must live on a mounted
   persistent disk/volume (`/data/athrix.db` in every config here).
   An ephemeral filesystem (serverless, free tiers without disks,
   plain container rootfs) **loses all accounts, incidents, outcomes
   and audit history on restart/redeploy**.
2. **Exactly one instance.** One replica / one machine / `--workers 1`.
   Two instances sharing or splitting one SQLite file will corrupt or
   diverge data. There is no Postgres/`DATABASE_URL` support; do not
   claim horizontal scaling.
3. **Back up before demo day** (`scripts/backup_db.py`, see
   `deployment.md`). A volume is not a backup.
4. **Do not use Vercel/serverless** for this app (see `deployment.md`).

## Files in this pack

| File | Purpose |
|---|---|
| `Dockerfile` | `python:3.12-slim`, non-root user (uid 10001), `uvicorn app:app --workers 1` on `$PORT` (default 8000), healthcheck `GET /api/health`, `/data` volume |
| `.dockerignore` | Keeps `.env`, `*.db`, backups, keys, tests out of the image |
| `docker-compose.yml` | Self-host/local: named volume `athrix-data`, bound to `127.0.0.1:8000`, read-only rootfs, `cap_drop: ALL` |
| `render.yaml` | Render Blueprint: Docker web service, 1 instance, 1 GB disk at `/data`, `/api/health` check, secrets as `sync: false` |
| `fly.toml` | Fly.io: one machine, Fly Volume `athrix_data` → `/data`, `force_https`, `/api/health` check |
| `railway.json` | Railway: Dockerfile build, 1 replica, `/api/health` check (volume + env vars are set in the dashboard — see below) |

## Production environment checklist (all hosts)

Set these **in the host's environment/secret store only** — never in
git, the image, `dist/`, slides or chat:

| Variable | Production value | Notes |
|---|---|---|
| `ATHRIX_ENV` | `production` | Disables `/docs`, Secure cookies, HSTS. Only behind HTTPS |
| `ATHRIX_DB_PATH` | `/data/athrix.db` | Must be on the persistent volume |
| `PORT` | host-provided | Render/Railway inject it; Fly/compose use 8000. The Dockerfile honours `$PORT` |
| `ATHRIX_ALLOW_SIGNUP` | `1`, then `0` | Create your accounts, then close signup (open signup + API keys = credit-burning abuse path) |
| `ATHRIX_MFA_ENCRYPTION_KEY` | long random value | Encrypts TOTP secrets at rest. Losing/changing it breaks enrolled MFA — store it in a secrets manager |
| `MEMORY_MODE` | `mock` or `hindsight` | `mock` = bannered local TF-IDF, **not** Hindsight. `hindsight` only with a real key |
| `HINDSIGHT_API_KEY` | secret | The app's own key; verify with `scripts/verify_hindsight.py` before claiming live memory |
| `HINDSIGHT_BASE_URL` | `https://api.hindsight.ai` | |
| `HINDSIGHT_BANK_PREFIX` | `recallops` | Per-organisation banks are `{prefix}-{organisation_id}` |
| `LLM_MODE` / `GROQ_API_KEY` | `disabled` / unset | Optional investigation leads only; enable deliberately, never by default |
| `ATHRIX_SSO_*` | see SSO guide | All four required or SSO stays off |

HTTPS: terminate TLS at the host (Render/Railway/Fly do this for their
domains; compose binds localhost — put Caddy/nginx/Cloudflare Tunnel
in front for anything public). Never serve production mode over plain
HTTP: Secure cookies will not be sent back and login will appear broken.

## Recommended host: Railway (Free first)

Checked against Railway's official pricing-plans docs on 2026-12-19
(https://docs.railway.com/pricing/plans): **Free = $0/month, $5 of
usage/month, no credit card, 1 replica, 0.5 GB RAM, 1 vCPU, 0.5 GB
volume storage**; services sleep when idle (wake delay on first
request — open the URL a few minutes before judging). Hobby is
$5/month (includes $5 usage, 5 GB volume, always-on) and **requires a
credit card** — upgrade only if sleep/wake or the 0.5 GB volume hurts.
Volume storage bills $0.15/GB/month of usage. Prices change; re-check
before signup. **Render alternative warning:** Render's free web
service has no persistent disk, so SQLite data is lost on
spin-down/redeploy — Render only works paid (smallest paid service +
disk). Fly.io alternative: $5/month usage on Free plan *with a card*,
512 MB machine ~$3.69/month + volume $0.15/GB/month (official pricing
docs, 2026-12-19), more CLI work.

### Railway exact steps (Rehan creates the account)

1. railway.com → sign up (GitHub login easiest) → **New Project →
   Deploy from GitHub repo** → select `ATHRIX`. `railway.json` in the
   repo selects the Dockerfile, 1 replica, `/api/health` healthcheck.
2. Service → **Volumes → Add Volume**, mount path exactly `/data`.
   Without this the SQLite DB is ephemeral and will be lost.
3. Service → **Variables** → add (values only here, never in git/chat):
   `ATHRIX_ENV=production`, `ATHRIX_DB_PATH=/data/athrix.db`,
   `MEMORY_MODE=hindsight`, `HINDSIGHT_API_KEY=<your key>`,
   `HINDSIGHT_BASE_URL=https://api.hindsight.ai`,
   `HINDSIGHT_BANK_PREFIX=recallops`,
   `ATHRIX_MFA_ENCRYPTION_KEY=<long random>`,
   `ATHRIX_ALLOW_SIGNUP=1` (set `0` after team accounts exist).
   Do NOT set `PORT` — Railway injects it; the Dockerfile honours it.
4. Settings → Networking → **Generate Domain**. Deploy.
5. Verify: open URL, sign up, create incident, restart service from
   dashboard, confirm record + login survive, check no mock banner
   (or honest mock if MEMORY_MODE=mock), then set
   `ATHRIX_ALLOW_SIGNUP=0` and redeploy.
6. Before judging: open the URL early to wake the sleeping service;
   keep the local laptop demo as backup.

## Path A — Docker Compose (self-host / rehearsal)

```bash
docker compose up --build -d
curl http://127.0.0.1:8000/api/health
# open http://127.0.0.1:8000, sign up, create a record
docker compose restart        # record must still be there
docker compose down           # keeps the athrix-data volume
# docker compose down -v      # DELETES the database — deliberate only
```

For live memory, export `MEMORY_MODE=hindsight` and
`HINDSIGHT_API_KEY` in your shell (or an uncommitted `.env`) before
`up`. For a public HTTPS deployment set `ATHRIX_ENV=production` and
front it with a TLS reverse proxy.

## Path B — Render (Blueprint)

1. Push the repo to GitHub (confirm `.env`/`*.db` are gitignored and no
   secret is in history).
2. Render dashboard → **New → Blueprint** → select the repo.
   `render.yaml` creates the Docker web service + 1 GB disk at `/data`.
3. When prompted, enter the `sync: false` secrets (Hindsight key, MFA
   key, SSO values if used). Leave unused ones blank.
4. Deploy, open the `*.onrender.com` URL, sign up, create a record,
   **restart the service from the dashboard**, confirm the record
   survived. Only then is it "deployed".
5. Set `ATHRIX_ALLOW_SIGNUP=0` and redeploy once accounts exist.

## Path C — Railway

1. Railway → **New Project → Deploy from GitHub repo**. `railway.json`
   selects the Dockerfile, 1 replica and the `/api/health` check.
2. **Attach a Volume** to the service with mount path `/data`
   (dashboard → service → Volumes). `railway.json` cannot declare
   this; without it the DB is ephemeral and will be lost.
3. Set the production env vars above in the service Variables tab
   (`ATHRIX_DB_PATH=/data/athrix.db`, `ATHRIX_ENV=production`, …).
   Railway injects `PORT`; the image honours it.
4. Generate a domain (Settings → Networking), deploy, then run the
   sign-up → restart → record-survives check. Keep replicas at 1.

## Path D — Fly.io

```bash
# edit app = "..." in fly.toml to a unique name first
fly launch --no-deploy
fly volumes create athrix_data --size 1 --region sin
fly secrets set ATHRIX_MFA_ENCRYPTION_KEY=<long-random> \
                HINDSIGHT_API_KEY=<key-if-using-hindsight>
fly deploy
fly scale count 1     # one machine only — SQLite + volume
fly open
```

Then run the same sign-up → `fly machine restart` → record-survives
check. `MEMORY_MODE` is `mock` in `fly.toml`; change it (and set the
secret) only when deliberately enabling live Hindsight.

## Cost / free-tier caveats — check current pricing

**No price or free-tier claim is made in this pack; verify current
pricing on each host before committing.** Generally, as of writing
and subject to change: persistent disks/volumes and always-on
instances are the features that tend to require a paid plan (e.g.
Render disks, Fly volumes/machines, Railway usage-based billing after
any trial credit), while free web tiers commonly sleep, spin down, or
lack persistent storage — each of which breaks or endangers the
SQLite file. Budget for the smallest paid instance + ~1 GB volume,
and treat any "free" route as a throwaway rehearsal unless the host
explicitly guarantees a persistent disk. Hindsight/Groq usage, if
enabled, is billed by those providers separately.

## Post-deploy verification (do not skip)

- [ ] `GET /api/health` and `GET /api/ready` return OK on the live URL
- [ ] Sign up a fresh organisation; seed/enter a known incident
- [ ] Restart/redeploy the service; the record and login still work
- [ ] `MEMORY_MODE` banner/status is honest (mock labelled, or live
      Hindsight verified via `scripts/verify_hindsight.py`)
- [ ] `ATHRIX_ALLOW_SIGNUP=0` after accounts exist; `/docs` disabled
- [ ] Backup taken off-host (`scripts/backup_db.py`) and restore drill
      rehearsed on a copy (see `deployment.md`)
- [ ] Secrets exist only in the host secret store — not in git/image/logs

## Honest feasibility before the hackathon

Deploying to **one** of these hosts is a half-day task for the team
*if* a paid persistent disk is acceptable and one person owns it; the
configs above remove the guesswork but have **not been run against a
live host from this repo**. The local laptop demo remains the
rehearsed primary path. Do not promise judges a live URL until the
post-deploy checklist above has passed on that URL; a failed live
deploy on demo day is worse than a reliable local demo.
