# ATHRIX

**Incident response agents forget which fixes actually worked. ATHRIX
remembers — it recalls engineer-confirmed outcomes (verified, failed, or
temporary) from Hindsight memory before the next similar incident, while
the engineer stays in control of every decision.**

Team PROJECT K presents ATHRIX, a self-learning, human-in-the-loop
incident intelligence agent built for the HackwithHyderabad 4.0
Hindsight persistent-memory hackathon. Codename RecallOps; the Python
package remains `recallops` (Hindsight bank/document ids and docs depend
on it).

Team: **Dasari Sumith — Team Leader, Mohammad Rehan Ali, G. Sree Satvik
Reddy**.

> **Status, honestly:** 514 automated tests pass in a clean environment
> (fake/mock providers, no live keys). Live Hindsight Retain/Recall/
> Reflect was reported verified on the team laptop on 2026-12-17
> (redacted record: `evidence/hindsight-live-2026-12-17.md`); a live
> re-record on the final build is still pending, so demo footage so far
> is labelled mock/simulated mode. There is no public live-demo URL yet —
> run it locally in under a minute (Getting Started below). Mock memory
> is bannered TF-IDF and is never presented as Hindsight.

## Demo

![ATHRIX system architecture](docs/assets/athrix-system-architecture.svg)

![Hindsight Retain / Recall / Reflect integration](docs/assets/hindsight-integration.svg)

![Retain and recall workflow](docs/assets/retain-recall-workflow.svg)

Diagrams of the real design. The interface is formal and classic — warm
off-white paper, deep navy and slate text, muted burgundy accent, serif
display headings, no neon or gradients. A guided demo sequence is in
`docs/demo-scripts.md`; the write-up of why outcome memory matters is
[Why Hindsight Needs Outcomes, Not Just Incident Reports](https://dev.to/mohammed_rehan_ali/why-hindsight-needs-outcomes-not-just-incident-reports-2129).

## Features

- **Outcome memory, not just incident reports** — Suggested and Attempted
  fixes are never retained; only engineer-confirmed Verified / Failed /
  Inconclusive outcomes are retained in Hindsight and recalled as
  possible leads (not proof) for the next similar incident.
- **Do-not-repeat warnings** — failed and temporary fixes surface as
  warnings with citations, so the same restart is not tried again blindly.
- **Human-in-the-loop by design** — no autonomous remediation
  (`auto_execute: false`); high-impact actions need engineer approval.
- **Incident Command Centre** — severity/SLA, assignment, escalation,
  post-mortems with a publish-to-retain learning loop, runbook
  effectiveness tracking, recurrence risk and blast-radius views.
- **SHIELD / SELF-HEAL / FUTUREGUARD** — security posture, measured
  health with human-approved recovery, and "what could break next?"
  warnings with evidence; no invented percentages or uptime claims.
- **Master + Enterprise + Final Trust modules** — Sentinel, Digital
  Twin, Autopilot orchestrator, Trust, Governance, Shadow Mode and more,
  each classified honestly (fully implemented / partial /
  demonstration-only / not implemented) in `IMPLEMENTATION_TRACKER.md`.
- **Pattern ML (advisory)** — Naive Bayes over 32 problem categories,
  98.19% on a synthetic held-out set (caveated in
  `docs/ml-pattern-model.md`); it supports, never replaces, Hindsight.
- **Complete local database** — SQLite schema v8, 49 tables,
  organisation-scoped queries, hashed passwords and session tokens,
  MFA and optional OIDC SSO (off by default), backup/restore scripts.
- **Windows desktop build** — double-click installer package, data and
  settings in `%LOCALAPPDATA%\ATHRIX`, no keys embedded.

## Tech Stack

| Layer | Technology |
|---|---|
| Backend | Python 3.12, FastAPI, Uvicorn, Pydantic |
| Frontend | Vanilla HTML/CSS/JavaScript in `dist/` (no build step, no secrets) |
| Database | SQLite (stdlib), schema v8 / 49 tables |
| Persistent memory | Hindsight (`hindsight-client`), per-organisation banks; bannered mock TF-IDF mode for offline demo |
| Optional LLM | Groq, disabled by default, server-side only, validated leads only |
| Desktop | Python launcher + `Install-ATHRIX.bat` package for Windows |
| Tests | pytest — 514 tests, fake Hindsight/Groq transports, no live keys |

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

## Getting Started

### Prerequisites

- Python 3.12
- No build step and no accounts for local mock mode; Node only for
  optional syntax checks
- A Hindsight API key only if you want live memory mode (your own key,
  kept in your local `.env` — see Environment Variables)

### Clone and run

```bash
git clone https://github.com/alimohammedrehan06-wq/ATHRIX.git
cd ATHRIX
cp .env.example .env   # defaults run in bannered mock mode
./run.sh               # http://127.0.0.1:8000
# Windows: run.bat
```

Windows desktop alternative: use the one-click `Install-ATHRIX.bat`
package (see Desktop app below) — no VS Code or terminal needed.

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
.venv/bin/python -m pytest -q     # 514 tests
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

## Usage

1. Sign up a fresh organisation (optionally seed the 78 labelled
   simulated stories).
2. Submit an incident through guided intake; review observed facts
   separated from hypotheses.
3. Check recalled prior experience — verified fixes as leads, failed or
   temporary fixes as warnings, each with citations.
4. Record the outcome as Suggested → Attempted → engineer-confirmed
   Verified successful / Failed / Inconclusive. Only confirmed outcomes
   are retained.
5. Submit a differently worded similar incident and see the
   recommendation change; use Reflect for cited patterns across
   experiences. A novel incident honestly reports no relevant history.

Synthetic fixture `fixtures/two_incident_demo.json`; 5–7 minute sequence
and on-screen evidence checklist in `docs/demo-scripts.md`. First incident
→ engineer-confirmed outcome → Retain panel → differently worded incident
→ Recall as a possible lead → failed/inconclusive history → Reflect with
source ids → limitations. The primary demo is the local laptop; say which
memory mode is on screen, and never present mock as real Hindsight.

## Environment Variables

Copy `.env.example` to `.env` locally and fill in your own values.
**Never commit `.env`** — it is gitignored, and every value below is a
placeholder. Secrets are server-side only and never belong in `dist/`.

| Variable | Purpose | Example / default |
|---|---|---|
| `MEMORY_MODE` | `mock` (bannered TF-IDF, NOT Hindsight) or `hindsight` | `mock` |
| `HINDSIGHT_BASE_URL` | Hindsight API endpoint | `https://api.hindsight.ai` |
| `HINDSIGHT_API_KEY` | Your Hindsight key (live mode only) | *(empty)* |
| `HINDSIGHT_BANK_PREFIX` | Per-organisation bank prefix | `recallops` |
| `ATHRIX_DB_PATH` | SQLite file location | `athrix.db` |
| `LLM_MODE` | Optional Groq layer: `disabled` or `groq` | `disabled` |
| `GROQ_API_KEY` | Your Groq key (only if LLM enabled) | *(empty)* |
| `GROQ_MODEL` | Groq model name | `openai/gpt-oss-120b` |
| `SEED_EMAIL` / `SEED_PASSWORD` | Laptop seeding only; read from the terminal environment by `scripts/seed.py`, not from `.env` | *(empty)* |

Full list with security, MFA and SSO options: `.env.example` and
`docs/setup-keys.md`. No database account or URL is needed.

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
**514 tests** (advanced build).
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
514 tests, schema v8/49 tables.

## Final release proof (2026-12-19)

Clean-environment full test suite: 514 passed, 0 failed, 0 skipped, 1 warning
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

Release proof recorded at commit `2ab6db62` on `main`.
Binary icon files (`desktop/athrix.ico`, `desktop/athrix.png`) and
`.github/workflows/build-desktop.yml` are included in the release
zips; the GitHub snapshot push carries text files only, so those
three files are zip-only in this release process.

## Folder Structure

```text
ATHRIX/
├── recallops/     FastAPI backend: analysis, memory adapter, stores,
│                  SHIELD, platform/enterprise modules, MFA, SSO
├── dist/          Frontend (hash SPA, no build step, no secrets)
├── desktop/       Windows desktop launcher and installer scripts
├── docs/          Architecture, Hindsight use, API contract, demo
│                  scripts, deployment and submission documents
│                  (docs/assets/ holds the diagrams above)
├── evidence/      Redacted verification records and test evidence
├── fixtures/      Labelled synthetic demo data
├── scripts/       Seed, Hindsight verification, backup/restore tools
├── tests/         pytest suite (514 tests)
├── app.py         Application entry point
├── run.bat        Windows local run
├── run.sh         Linux/macOS local run
└── .env.example   Environment template (placeholders only)
```

## Contributing

Issues and pull requests are welcome. Please keep the project's honesty
rules: mock/simulated behaviour stays visibly labelled, no feature is
claimed beyond its evidence, tests accompany behaviour changes
(`python -m pytest -q`), and no secret, `.env`, database file or real
user data is ever committed. Coding agents were used in building ATHRIX;
contributors should review and be able to explain their changes.

## License

No license has been selected yet, so default copyright applies and the
code is shared for hackathon review. The team will add a license file
once they agree on terms — please ask before reusing the code beyond
review.

## Author

Built by **Team PROJECT K** for HackwithHyderabad 4.0:

- Dasari Sumith — Team Leader
- Mohammad Rehan Ali — [GitHub](https://github.com/alimohammedrehan06-wq) ·
  [Dev.to](https://dev.to/mohammed_rehan_ali/why-hindsight-needs-outcomes-not-just-incident-reports-2129)
- G. Sree Satvik Reddy
