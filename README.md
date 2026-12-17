# PROJECT-K — AI-Powered Self-Learning Incident Intelligence Agent

> **Formal edition update (17 Dec 2026).** The interface was redesigned
> formal and classic — warm off-white paper, deep navy and slate text,
> muted burgundy accent, serif display headings, thin borders, no neon,
> glow or gradients. The database is complete local SQLite (schema v2,
> 13 tables including ML model/evaluation/prediction records; see
> `docs/database.md`), with backup (`scripts/backup_db.py`) and
> paginated list endpoints. A pattern ML model (Naive Bayes, stdlib
> only) is trained on synthetic pattern templates distinct from the 78
> seed stories and 26 benchmark cases, measured on a separate held-out
> set (accuracy 0.95, top-3 1.00, OOD rejection 1.00, synthetic caveats
> in `docs/ml-pattern-model.md`); it is advisory only and does not
> replace Hindsight memory. Live Hindsight verification, genuine Band
> AI use, GitHub push, demo video and submission remain pending.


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

> Honesty: local only so far. No live Hindsight or Groq call has been
> made from this repo/app; the app has no live key, deployment, repo URL
> or live metric. Structured records persist in local SQLite;
> `MEMORY_MODE=mock` is bannered TF-IDF memory, NOT Hindsight;
> seed/fixture data is simulated and labelled; configured ≠ verified.
> Visual layout was not screenshot-verified (no browser available).
> A separate Muse Hindsight connection was checked read-only and showed
> 0 banks — that is not this app's integration, and the app still needs
> its own key. See `PDF_COMPLIANCE_AUDIT.md` and `HANDOFF_REPORT.md`.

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
  MEM --> HS[Hindsight per-org bank - coded, fake-tested, NOT live-tested]
  MEM --> MOCK[Mock TF-IDF - NOT Hindsight]
  API --> DATA[Structured records: persistent local SQLite project-k.db]
```

Pages: login/signup, overview dashboard, new incident, incident
detail/intelligence, Hindsight Memory Centre + memory item, investigation
history, analytics, tools (deploy risk + caveated simulated benchmark),
settings/service status, help/about, not-found. Central API client, no
build step, no polling, only real backend routes (19). Bootstrap is loaded
once and reused; analysis/recall/reflect run on explicit user action.

SQLite (`PROJECT_K_DB_PATH`, default `project-k.db` in the repo root)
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
incident, Reflect across experiences. **Current proof level: implemented
and fake-client tested; the live gate is blocked because the app has no
Hindsight key yet. Mock output is never Hindsight evidence.**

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
- Limitations: live ranking, paraphrase quality, thresholds, tags,
  consolidation, mission/disposition and real Hindsight persistence are
  unverified; `scripts/verify_hindsight.py` is UNTESTED LIVE (only
  refusal guards tested) and is the first live check once a key exists.
  Details: `docs/hindsight-use.md`, `docs/setup-keys.md`, `evidence/`.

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
unzip project-k-formal.zip
cd project-k-formal
./run.sh        # http://127.0.0.1:8000
# Windows: run.bat
```

Sign up a fresh organisation (optional 78 simulated seed stories). There is
no hard-coded or shared account. Data persists in `project-k.db` across
restarts. To back up: stop the app and copy `project-k.db`. To reset
safely: stop the app first, then delete or move `project-k.db`; the next
start creates a fresh empty database. Never delete it while the app is
running, and never commit `project-k.db` or `.env`. Mock memory is
bannered TF-IDF, NOT Hindsight — a restart proves SQLite persistence,
not Hindsight persistence.

## Test

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q     # 160 passed, 1 warning (fresh-unzip run)
node --check dist/app.js && node --check dist/api.js
```

Pinned requirements. Tests cover the end-to-end local lifecycle
(failed/inconclusive/verified, duplicate outcome, differently worded mock
recall, reflect traceability), SQLite restart persistence, tenant
isolation, fake Hindsight client and fake Groq transport, correlation
IDs, frontend control/route audit, guardrails and failure paths. No
network or live keys in tests.

## Demo flow

Synthetic fixture `fixtures/two_incident_demo.json`; 5–7 minute sequence
and on-screen evidence checklist in `docs/demo-scripts.md`. First incident
→ engineer-confirmed outcome → Retain panel → differently worded incident
→ Recall as a possible lead → failed/inconclusive history → Reflect with
source ids → limitations. The primary demo is the local laptop; say which
memory mode is on screen, and never present mock as real Hindsight.

## Environment

Copy `.env.example` to `.env` locally (never commit it; placeholders only).
`PROJECT_K_DB_PATH` (default `project-k.db` in the repo root),
`MEMORY_MODE` (`mock`|`hindsight`), `HINDSIGHT_BASE_URL`,
`HINDSIGHT_API_KEY`, `HINDSIGHT_BANK_PREFIX`, `HINDSIGHT_TIMEOUT_SECONDS`,
`HINDSIGHT_MAX_RETRIES`, laptop-only `SEED_EMAIL`/`SEED_PASSWORD` if the
seed script is used, and optional `LLM_MODE` (`disabled`|`groq`),
`GROQ_API_KEY`, `GROQ_MODEL`, `GROQ_BASE_URL`, `LLM_TIMEOUT_SECONDS`,
`LLM_MAX_RETRIES`. Secrets are server-side only. No database account or
URL is needed.

## Go real (manual, in order)

1. `START_HERE.md` — organiser answers; the app's own Hindsight key in
   `.env`, then the exact live verification script, seeding and
   threshold tuning.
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
`docs/API_CONTRACT.md` · `docs/INVENTORY.md` · `docs/architecture.md` ·
`docs/hindsight-use.md` · `docs/setup-keys.md` · `docs/deployment.md` ·
`docs/comparison.md` · `docs/demo-scripts.md` ·
`docs/demo-video-storyboard.md` · `docs/demo-day-plan.md` ·
`docs/pitch-and-slides.md` · `docs/judge-qa.md` ·
`docs/benchmark-report.md` · `docs/article-draft.md` · `docs/social-posts.md` ·
`docs/content-checklist.md` · `docs/submission-checklist.md` ·
`docs/organiser-questions.md` · `docs/band-ai-note.md`
