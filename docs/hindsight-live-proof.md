# Hindsight live-proof package — run this on Rehan's laptop

> **Status in the build workspace: BLOCKED (honest).** No app Hindsight
> key is available in Muse's workspace, so no live Retain/Recall/Reflect
> can be run or re-verified there. Anything shown from that workspace is
> bannered mock TF-IDF (`MEMORY_MODE=mock`), which is **NOT Hindsight**
> and must never be relabelled, re-captioned or recorded as live memory.
> The only live evidence on record is the reported 2026-12-17 laptop run
> (`../evidence/hindsight-live-2026-12-17.md`, throwaway bank
> `recallops-verify-test-edc006b7`, synthetic data). This package exists
> so the final build + dedicated demo bank get their own primary
> evidence, captured by a human on the laptop that holds the key.
> Background: `hindsight-use.md`; key handling: `setup-keys.md`.

## 1. Dedicated demo bank configuration

Banks are per organisation: `{HINDSIGHT_BANK_PREFIX}-{organisation_id}`
(`recallops/memory.py`; prefix default `recallops`). For the demo, use a
dedicated prefix and a fresh organisation so demo memories never mix
with verification or other organisations:

```ini
# .env on Rehan's laptop ONLY (never committed, never pasted in chat)
MEMORY_MODE=hindsight
HINDSIGHT_BASE_URL=https://api.hindsight.ai
HINDSIGHT_API_KEY=<app's own key, from the password manager — typed
                  directly into this local file, nowhere else>
HINDSIGHT_BANK_PREFIX=athrix-demo
```

- Demo organisation bank will then be `athrix-demo-{organisation_id}`
  (record the exact id in the evidence template below; the organisation
  id is assigned at signup, so it cannot be known in advance).
- The verify script (step 3) derives its throwaway bank from the same
  prefix: `athrix-demo-verify-test-{8 hex chars}`. It refuses any
  `--bank-id` that does not match `*-verify-test-*`, so it can never
  write to the demo organisation bank.
- Sign up a **fresh** demo organisation in the app; seed it from the
  laptop (step 4), never live on stage. Simulated seed stories stay
  labelled simulated in both SQLite and Hindsight metadata.
- One key, server-side only: the key lives in the laptop `.env` (or a
  password manager) and in the server process environment. Never in
  chat, git, slides, screenshots, `dist/`, or a shared document. Any
  key ever pasted into chat is compromised: revoke it, issue a new one,
  and put only the new one in `.env`.

## 2. Laptop preparation (exact steps)

1. Unzip/clone the final build on the laptop; confirm which copy is
   canonical (folder name + commit if from GitHub) and record it in the
   template. Do not run an older folder by mistake.
2. Copy `.env.example` to `.env` in the repo root. Edit `.env` locally
   with the four lines above. Restrict the file to your user
   (Windows: file Properties → Security; POSIX: `chmod 600 .env`).
3. Start the app the normal way (`run.bat` on Windows, `./run.sh`
   elsewhere) and confirm: **no mock banner**, service status shows
   Hindsight mode. "Hindsight (configured)" alone is not verification —
   configured ≠ verified; the runs below are the verification.
4. Keep a redaction habit for every screenshot: no `.env`, no key, no
   password manager, no private tabs, no personal email visible.

## 3. Verify script — synthetic throwaway bank (real flags only)

`scripts/verify_hindsight.py` is the only verification entry point.
It refuses to run without the explicit write flag, a key, and an
explicit base URL. Run it from the repo root on the laptop (PowerShell
shown; bash equivalents set the same variables inline). The key comes
from your local environment/`.env` handling — do not type it into a
shared terminal recording or paste it anywhere:

```powershell
$env:HINDSIGHT_BASE_URL = "https://api.hindsight.ai"
# HINDSIGHT_API_KEY: set it in this shell from your password manager,
# or rely on the same value already present in your local .env setup.
$env:HINDSIGHT_BANK_PREFIX = "athrix-demo"
python -m scripts.verify_hindsight --i-understand-this-writes-to-hindsight
```

What it does (synthetic, labelled simulated, no real incident/person/
secret): creates the throwaway `athrix-demo-verify-test-{run}` bank,
retains one synthetic verified-successful experience
(`VERIFY-VERIFIED-1`) and one synthetic failed experience
(`VERIFY-FAILED-1`), recalls with a differently worded paraphrase
query, reflects, and prints retain references, bank id, timestamps,
recall ranks/scores and reflect `based_on` citations. Exit code is
non-zero if any step fails or the verified memory is not recalled —
record a failure as a failure; never tune the script into a pass.

Then prove persistence from a **fresh process** (new terminal, same
env vars) with the exact command the first run prints:

```powershell
python -m scripts.verify_hindsight --i-understand-this-writes-to-hindsight `
    --check-persistence --bank-id athrix-demo-verify-test-<printed id>
```

That second process is strictly read-only (recall/reflect only; bank
auto-creation is disabled for it). If the verified memory comes back,
persistence across processes is proven. Delete the throwaway bank in
the Hindsight dashboard afterwards if you wish, and record that you
did (or did not).

## 4. Seed the dedicated demo bank (laptop only, minutes + credits)

Sign up the fresh demo organisation in the running app first (the seed
script logs in as that existing owner; it never creates an account).
With `SEED_EMAIL`/`SEED_PASSWORD` for that demo owner in the local
environment only (never a personal password, never chat):

```powershell
python -m scripts.seed --hindsight
```

This bulk-seeds the 78 simulated stories into local SQLite and retains
them into `athrix-demo-{organisation_id}` (stable `document_id`
upsert, so re-running does not duplicate). It prints the bank id and
retained/failed counts — capture both. Expect minutes and credit use;
never seed live on stage. Note: the script's own docstring records
that its Hindsight half had not been run live when written — this run
is what changes that, so record the outcome either way.

## 5. In-app proof sequence (record/screenshot each step)

On the final build, signed in to the demo organisation, real mode
(no mock banner visible in any frame):

1. **Novel incident first:** a fresh-organisation-style incident with
   no relevant history must honestly show "no relevant history" — no
   invented cause. Screenshot it.
2. **Memory On:** create the differently worded follow-up incident;
   capture recalled memories with ranks/scores, outcome labels
   (verified vs failed/temporary), the Do-NOT warning for the failed
   fix, and Reflect text with its citations.
3. **Memory Off:** same incident, Memory Off comparison — labelled
   generic runbook, no memory consulted (not an LLM, not a same-model
   ablation). Screenshot side by side with Memory On.
4. **Learn live:** Suggested → Attempted → engineer-confirmed
   Verified successful with evidence; capture the retain reference /
   `document_id` / bank shown, then re-ask and show the new memory
   recalled.
5. **Restart persistence:** fully stop and restart the app (and, for
   the strongest claim, use a fresh terminal/process), sign in again,
   re-run the recall. Label the two persistences separately: SQLite
   restart proves structured records; the fresh-process verify check
   (step 3) plus post-restart recall prove Hindsight memory. Never
   stage a SQLite restart as Hindsight persistence.
6. **Organisation isolation:** sign up/sign in to a second, fresh
   organisation and run the same query — it must show no relevant
   history from the demo bank (per-organisation banks; another
   organisation's records are 404, never visible). Screenshot it.

## 6. Evidence template (fill in, redact, save under `evidence/`)

Copy this block into a dated file (e.g.
`evidence/hindsight-live-proof-<YYYY-MM-DD>.md`), fill every field
from the actual run, and re-open saved screenshots to check nothing
secret is visible before sharing:

```text
Run date/time (with timezone):
Run by / laptop:
Build identity (folder/zip name, commit SHA if known, app version shown):
MEMORY_MODE / HINDSIGHT_BASE_URL (no key, ever):
HINDSIGHT_BANK_PREFIX: athrix-demo
Verify throwaway bank id: athrix-demo-verify-test-________
Demo organisation bank id: athrix-demo-________
Second (isolation) organisation bank id: athrix-demo-________

RETAIN (verify script)
  VERIFY-VERIFIED-1 reference / document_id / retained_at / is_hindsight:
  VERIFY-FAILED-1   reference / document_id / retained_at / is_hindsight:
SEED (demo bank)
  Stories retained / failed (script output counts):
  Seed start/end timestamps:
RECALL (paraphrase query, verbatim):
  Rank / memory id / outcome_state / score for every hit:
REFLECT
  based_on citations (incident/memory ids):
  Reflect duration, if shown:
FRESH-PROCESS PERSISTENCE (--check-persistence)
  Command run (bank id only, no key) / result / timestamp:
APP RESTART PERSISTENCE
  Restart time / post-restart recall result:
MEMORY ON vs OFF
  On: recalled ids + scores + Do-NOT warning shown? (screenshot file)
  Off: generic-runbook label visible? (screenshot file)
NOVEL INCIDENT
  "No relevant history" shown? (screenshot file)
ORG ISOLATION
  Second organisation same-query result: (screenshot file)
FAILURES / SURPRISES (record honestly, including timeouts):
THROWAWAY BANK DELETED AFTERWARDS? yes/no
REDACTION CHECK: screenshots re-opened, no key/.env/email visible: yes/no
```

## 7. What this proves, and what it does not

A completed run proves: live Retain/Recall/Reflect on the final build
against the dedicated demo bank, paraphrase recall with outcome
labels, cited reflection, fresh-process and post-restart persistence,
Memory On/Off difference, and organisation isolation — with synthetic/
simulated data, labelled as such. It does not prove production
accuracy, real-world recovery improvement, observation consolidation,
or threshold tuning for every paraphrase; quote scores only as the
scores of that run. Until this package is run on the laptop, the
honest status remains: **live proof for the final build/demo bank is
BLOCKED in the build workspace (no key there) and pending on Rehan's
laptop**; mock footage stays labelled mock.
