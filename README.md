# ATHRIX — AI-Powered Self-Learning Incident Intelligence Agent

> **Formal edition update (17 Dec 2026).** The interface was redesigned
> formal and classic — warm off-white paper, deep navy and slate text,
> muted burgundy accent, serif display headings, thin borders, no neon,
> glow or gradients. The database is complete local SQLite (schema v8,
> 49 tables including ML model/evaluation/prediction records and the
> advanced-build tables; see
> `docs/database.md`), with backup (`scripts/backup_db.py`) and
> paginated list endpoints. A pattern ML model (Naive Bayes, stdlib
> only) is trained on synthetic pattern templates distinct from the 78
> seed stories and 26 benchmark cases, measured on a separate held-out
> set (accuracy 0.9819 across 32 categories, top-3 0.9962, OOD rejection 1.00, synthetic caveats
> in `docs/ml-pattern-model.md`); it is advisory only and does not
> replace Hindsight memory. Live Hindsight verification was reported PASSED 2026-12-17 on Rehan's
> laptop (see Honesty below and `evidence/hindsight-live-2026-12-17.md`);
> genuine Band AI use, demo video and submission remain pending.


Team: **Dasari Sumith — Team Leader, Mohammad Rehan Ali, G. Sree Satvik Reddy**.
Codename RecallOps; the Python package remains `recallops` (Hindsight
bank/document ids and docs depend on it).

Decision support for engineers: submit an incident, see observed facts
separated from hypotheses, recall potentially relevant past experiences as
leads (not proof), record Suggested → Attempted → engineer-confirmed
**Verified successful / Failed / Inconclusive** outcomes, and retain
confirmed experiences for the next incident. No autonomous remediation,
`auto_execute: false`. The core analysis is deterministic; an optional Groq
LLM layer is disabled by default (below).

> Honesty: Live Hindsight verification was reported PASSED on 2026-12-17 on Rehan's laptop (VS Code Copilot report; not run in this workspace): throwaway bank `recallops-verify-test-edc006b7`, both synthetic Retains `is_hindsight=True`, Recall verified rank 1 score 0.85 + failed rank 3 score 0.5412, Reflect cited records (8.43s), fresh-process read-only persistence passed, app via `run.bat` with no mock banner and status "Hindsight (configured)", fresh-org incident honestly showed no relevant history. Redacted record: `evidence/hindsight-live-2026-12-17.md`. No keys/secrets recorded; no live Groq verification claimed.
> Structured records persist in local SQLite;
> `MEMORY_MODE=mock` is bannered TF-IDF memory, NOT Hindsight;
> seed/fixture data is simulated and labelled; configured ≠ verified
> (the status wording alone is not the verification). Visual layout
> was not screenshot-verified in this workspace. The pattern-ML
> 98.19% figure is synthetic held-out accuracy only (caveated in
> `docs/ml-pattern-model.md`), not real-world accuracy. See
> `PDF_COMPLIANCE_AUDIT.md` and `HANDOFF_REPORT.md`.

Start with [START_HERE.md](START_HERE.md), then `PDF_COMPLIANCE_AUDIT.md`.

> Stack note: an earlier design used Xano for structured data. Xano is
> not mandatory in the hackathon PDF, so it was dropped to keep the app
> simple: the only structured store is persistent local SQLite, and no
> account is needed to run locally.

## Architecture

```mermaid
flowchart LR
  E[Engineer] --> UI[Frontend dist/ hash SPA - no secrets]
  UI --> API[FastAPI recallops/main.py - validation, guardrails, X-Request-ID]
  API --> DET[Deterministic analysis: facts, leads, why_relevant, missing_evidence]
  API -. optional, disabled by default .-> LLM[Groq LLM recallops/llm.py - validated leads only]
  API --> MEM[Memory provider recallops/memory.py]
  MEM --> HS[Hindsight per-org bank - live verification reported 2026-12-17 on Rehan's laptop]
  MEM --> MOCK[Mock TF-IDF - NOT Hindsight]
  API --> DATA[Structured records: persistent local SQLite athrix.db]
```

Pages: login/signup, overview dashboard, new incident, incident
detail/intelligence, Hindsight Memory Centre + memory item, investigation
history, analytics, tools (deploy risk + caveated simulated benchmark),
settings/service status, help/about, not-found. Central API client, no
build step, no polling, only real backend routes (19). Bootstrap is loaded
once and reused; analysis/recall/reflect run on explicit user action.

SQLite (`ATHRIX_DB_PATH`, default `athrix.db` in the repo root)
holds organisations, users, sessions, incidents, notes, actions,
structured memories, timeline and audit fields. Passwords are pbkdf2
hashes, session tokens are stored hashed, every query is
organisation-scoped (tenant isolation; cross-org ids are 404), incident
and outcome submission are idempotent via `client_request_id`, and the
five outcome states are server-enforced. Records survive an app restart.
SQLite is the structured record store, not semantic memory — that is
Hindsight's job. No Postgres/`DATABASE_URL` support is implemented.

## Hindsight

Hindsight is the intended persistent experience-memory core: Retain
engineer-confirmed outcomes, Recall relevant prior experience for a new
incident, Reflect across experiences. **Current proof level: implemented,
fake-client tested, and live verification reported PASSED 2026-12-17 on
Rehan's laptop (throwaway bank `recallops-verify-test-edc006b7`; not run
in this workspace — see `evidence/hindsight-live-2026-12-17.md`). Mock
output is never Hindsight evidence.**

- Deployment choice: Hindsight Cloud in `.env.example`
  (`HINDSIGHT_BASE_URL=https://api.hindsight.ai`). Code default if unset is
  `http://localhost:8888`, so always set the base URL explicitly.
- Auth/SDK: `hindsight-client==1.3.2`; API key via the SDK `api_key`
  keyword, server-side only, never in `dist/`.
- Bank: per organisation, `{HINDSIGHT_BANK_PREFIX}-{organisation_id}`.
- Flow: confirmed outcome → enriched redacted experience text +
  metadata/provenance (actor email never retained), stable `document_id`
  upsert → retain reference/timestamp/provider on screen; new incident →
  provider-ranked recall mapped to structured records with score
  components, outcome labels, source links, "Possible lead, not proof";
  reflect → provider interpretation separate from local recurring /
  non-repeated counts with source memory/incident ids. Unavailable or
  invalid credentials → explicit `memory_unavailable`, no fake fallback.
  Mock retain has a local-only reference and null document/bank.
- Limitations: the reported live run used synthetic data in a throwaway
  bank; demo-bank seeding, paraphrase breadth, threshold tuning, tags,
  consolidation and mission/disposition behaviour still need checking
  on the final demo build/bank before recording. Re-run
  `scripts/verify_hindsight.py` / the demo flow on the final build and
  record it. Details: `docs/hindsight-use.md`, `docs/setup-keys.md`,
  `evidence/hindsight-live-2026-12-17.md`.

## Optional LLM (disabled by default)

`recallops/llm.py`: Groq, default model `openai/gpt-oss-120b`. No call is
made unless `LLM_MODE=groq` AND `GROQ_API_KEY` are both set server-side.
Evidence-only redacted prompt; strict JSON validation discards the whole
output on malformed shape or an unknown citation; timeout + bounded
429/5xx retry; `analysis.llm` degrades honestly (disabled / unavailable /
invalid_output / ok) without changing deterministic analysis. A configured
LLM is `verified: null` until a real call succeeds. Fake-transport tests
only; no live Groq call has been made from the app. (Separate Muse-side
Groq connection checks returned 403 Forbidden three times and no
generation was run; if the team enables Groq, the app needs its own
working key in `.env`.)

## Run locally (zero accounts)

Prerequisites: Python 3.12. No build step; Node only for optional syntax
checks.

```bash
unzip athrix-formal.zip
cd athrix-formal
./run.sh        # http://127.0.0.1:8000
# Windows: run.bat
```

Sign up a fresh organisation (optional 78 simulated seed stories). There is
no hard-coded or shared account. Data persists in `athrix.db` across
restarts. To back up: `python scripts/backup_db.py` (online backup, verified; see `docs/deployment.md` restore drill). To reset
safely: stop the app first, then delete or move `athrix.db`; the next
start creates a fresh empty database. Never delete it while the app is
running, and never commit `athrix.db` or `.env`. Mock memory is
bannered TF-IDF, NOT Hindsight — a restart proves SQLite persistence,
not Hindsight persistence.

## Test

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q     # 463 tests
node --check dist/app.js && node --check dist/api.js
```

Pinned requirements. Tests cover the end-to-end local lifecycle
(failed/inconclusive/verified, duplicate outcome, differently worded mock
recall, reflect traceability), SQLite restart persistence, tenant
isolation, fake Hindsight client and fake Groq transport, correlation
IDs, frontend control/route audit, guardrails and failure paths. No
network or live keys in tests.

## ATHRIX SHIELD / SELF-HEAL / FUTUREGUARD

Hindsight remembers, **ATHRIX SELF-HEAL** repairs recoverable
faults, **ATHRIX FUTUREGUARD** prepares employees for **WHAT COULD
BREAK NEXT?**, and **ATHRIX SHIELD** watches security posture —
all human-in-the-loop inside the **Incident Command Centre**
dashboard. SHIELD (Settings, `GET /api/shield/status`) shows
posture and Security Monitor alerts as suspicious (not confirmed)
vs confirmed, with MFA/sessions/API-key counts and no secret
values. SELF-HEAL (`GET /api/selfheal/status`,
`POST /api/selfheal/recover`) shows measured health — Healthy /
Degraded / Recovering / Unavailable — checks and recovery log,
with human-approved Recheck health, Retry outbox and allowlisted
recovery; no 100% uptime claim. FUTUREGUARD (`GET /api/futureguard`,
`POST /api/futureguard/ack`, `POST /api/futureguard/outcome`, on
Command + Intelligence) shows risk level (Low/Medium/High/
Critical), signals, historical evidence, preventive action and a
preparation checklist; predicted is not confirmed and no
percentage is invented. The **Dependency Risk Map**
(`GET /api/dependencies/risk-map`, Intelligence) is the blast-
radius view with risk and preventive actions; downstream impact
is potential, not guaranteed. Summary endpoint:
`GET /api/command-centre`. Full contract:
`docs/advanced-features.md`; implementation report and remaining
risks: `HANDOFF_REPORT.md`.

## Demo flow

Synthetic fixture `fixtures/two_incident_demo.json`; 5–7 minute sequence
and on-screen evidence checklist in `docs/demo-scripts.md`. First incident
→ engineer-confirmed outcome → Retain panel → differently worded incident
→ Recall as a possible lead → failed/inconclusive history → Reflect with
source ids → limitations. The primary demo is the local laptop; say which
memory mode is on screen, and never present mock as real Hindsight.

## Environment

Copy `.env.example` to `.env` locally (never commit it; placeholders only).
`ATHRIX_DB_PATH` (default `athrix.db` in the repo root),
`MEMORY_MODE` (`mock`|`hindsight`), `HINDSIGHT_BASE_URL`,
`HINDSIGHT_API_KEY`, `HINDSIGHT_BANK_PREFIX`, `HINDSIGHT_TIMEOUT_SECONDS`,
`HINDSIGHT_MAX_RETRIES`, laptop-only `SEED_EMAIL`/`SEED_PASSWORD` if the
seed script is used, and optional `LLM_MODE` (`disabled`|`groq`),
`GROQ_API_KEY`, `GROQ_MODEL`, `GROQ_BASE_URL`, `LLM_TIMEOUT_SECONDS`,
`LLM_MAX_RETRIES`. Secrets are server-side only. No database account or
URL is needed.

## Go real (manual, in order)

1. `START_HERE.md` — organiser answers; keep the app's own Hindsight key
   only in `.env`, re-run verification + demo flow on the final build/
   demo bank, then seeding and threshold tuning.
2. Band AI genuine use/note, real browser QA, GitHub for code submission.
3. Rehearsals, demo video, per-member content, submission. Groq is
   optional throughout.
4. `docs/deployment.md` — local laptop first; optional hosting only on a
   persistent-disk host (untested), and why Vercel's ephemeral
   filesystem must not be claimed to persist SQLite.

Endpoints: `docs/API_CONTRACT.md`. Band AI: `docs/band-ai-note.md` (fill
genuinely). Coding agents were used; the team must review and be able to
explain the code.

## Docs index

`PDF_COMPLIANCE_AUDIT.md` · `HANDOFF_REPORT.md` · `evidence/` ·
`docs/advanced-features.md` · `docs/API_CONTRACT.md` · `docs/INVENTORY.md` · `docs/architecture.md` ·
`docs/hindsight-use.md` · `docs/setup-keys.md` · `docs/deployment.md` ·
`SECURITY.md` · `docs/comparison.md` · `docs/demo-scripts.md` · `docs/suitable-repositories.md` ·
`docs/demo-video-storyboard.md` · `docs/demo-day-plan.md` ·
`docs/pitch-and-slides.md` · `docs/judge-qa.md` ·
`docs/benchmark-report.md` · `docs/article-draft.md` · `docs/social-posts.md` ·
`docs/content-checklist.md` · `docs/submission-checklist.md` ·
`docs/organiser-questions.md` · `docs/band-ai-note.md`

## Desktop app (Windows)

Double-click desktop build: see [desktop/README-DESKTOP.md](desktop/README-DESKTOP.md). Download `ATHRIX-Setup.exe` from GitHub Releases (built by `.github/workflows/build-desktop.yml` on windows-latest), or use the one-click `Install-ATHRIX.bat` package. Data/settings in `%LOCALAPPDATA%\ATHRIX`; no keys embedded.

## Advanced build

Incident command (SLA/assignment/escalation/workflow), post-mortem
generator with a publish→retain learning loop, runbook effectiveness
tracking, recurrence risk / blast radius / similar-incident graph /
what-changed, API-key webhook ingestion with deduplication, log
redaction preview, notifications, saved views/search, exports, audit
viewer, session management, organisation MFA-required + retention,
a memory outbox so a Hindsight outage queues (never loses) a retain,
`GET /api/ready`, and the SHIELD / SELF-HEAL / FUTUREGUARD /
Dependency Risk Map / Incident Command Centre naming layer above. Full contract: `docs/advanced-features.md`;
endpoints: `docs/API_CONTRACT.md`; schema v8/49 tables:
`docs/database.md`; security: `SECURITY.md`. Test count:
**463 tests** (advanced build).
Pattern ML unchanged: advisory, 98.19% synthetic held-out across 32
categories, caveated.

### Compliance summary (full table: `PDF_COMPLIANCE_AUDIT.md`)

| PDF phrase | Where to see it |
|---|---|
| remembers past incidents | Memory Centre; `POST /api/memory/recall` |
| root causes | Incident detail hypotheses vs confirmed cause; post-mortem editor |
| resolution steps | Incident actions timeline; post-mortem resolution section |
| which runbooks worked (and failed/temporary) | Runbooks + Analytics effectiveness counts with incident evidence |
| learns from post-mortems | Publish post-mortem → lesson retained → recalled as warning on the next similar incident |
| suggests faster fixes for similar issues | Diagnosis suggested fix + first check, citing the prior verified fix, excluding failed/temporary ones |
| production-down speed/value (every minute counts) | Webhook ingestion with dedup, command board SLA clocks, assignment/escalation — no invented MTTR/downtime numbers |

## Master + Enterprise + Final Trust platform

ATHRIX now includes SENTINEL, DIGITAL TWIN, CHAOS PREDICTOR,
DEPLOYMENT GUARD, TEAM BRAIN, ROOTCAUSE DNA, COST GUARD, COMMANDER,
KNOWLEDGE GRAPH, QUALITY WATCH, AUTOPILOT, TRUST, DISASTER SHIELD,
GAME DAY, BUSINESS IMPACT, DRIFT WATCH, GOVERNANCE, INTELLIGENT
ROUTER, ATHRIX CONNECT, INCIDENT TIME MACHINE, LEARNING SCORE,
SHADOW MODE, Memory Governance, Zero Trust, Uncertainty Engine,
Global Intelligence imports (sharing disabled), Offline Resilience,
Customer Trust Report (PDF), One-Click Demo and the Central
Intelligence Orchestrator. See `docs/master-platform.md`,
`docs/enterprise-expansion.md`, `docs/final-trust-upgrade.md`,
`IMPLEMENTATION_TRACKER.md`, `IMPLEMENTATION_REPORT.md`.
463 tests, schema v8/49 tables.

## Final release proof (2026-12-19)

Clean-environment full test suite: 463 passed, 0 failed, 0 skipped, 1 warning
(StarletteDeprecationWarning: httpx with starlette.testclient) in
176.43s. Environment: fresh unzip of `athrix-formal.zip` to a clean
directory, fresh venv, `pip install -r requirements-dev.txt`,
Python 3.12.3, pytest 9.2.0, no `.env`/live keys (tests use
fake/mock providers).

Final demonstration status: the One-Click Demo and simulated
flows are demonstration-only and labelled simulated/mock; they are
not live Hindsight and not production evidence. Live Hindsight in
the build workspace is blocked (no app Hindsight key is available
to that workspace), so no live Retain/Recall/Reflect was re-run
there for this release; the earlier live verification reported on
the team laptop on 2026-12-17 remains recorded in
`evidence/hindsight-live-2026-12-17.md` and was not re-verified in
the workspace. A live re-record with the team's own key remains a
human step. Classifications unchanged: Cost Guard and Intelligent
Router are limited integration; ATHRIX Connect and One-Click Demo
are demonstration-only; cross-company sharing is
disabled/not implemented.

Release commit: `<final-release-commit>` (placeholder at
packaging time; the confirmed SHA is recorded in
`ATHRIX-final-test-report.md` delivered with the release zips).
Binary icon files (`desktop/athrix.ico`, `desktop/athrix.png`) and
`.github/workflows/build-desktop.yml` are included in the release
zips; the GitHub snapshot push carries text files only, so those
three files are zip-only in this release process.
