# Architecture

> ATHRIX — AI-Powered Self-Learning Incident Intelligence Agent. Team: Dasari Sumith (Team Leader), Mohammad Rehan Ali, G. Sree Satvik Reddy. Codename/package: RecallOps/`recallops`. Pages: login/signup, overview, new incident, incident detail, Memory Centre/item, history, analytics, tools, settings, help. Optional Groq LLM layer disabled by default (deterministic local structuring is the core; validated LLM leads only if explicitly enabled, never facts); persistent local SQLite for structured records (no account needed locally); live Hindsight verification reported PASSED 2026-12-17 on Rehan's laptop (`../evidence/hindsight-live-2026-12-17.md`); no live Groq verification claimed; `MEMORY_MODE=mock` is bannered TF-IDF (NOT Hindsight), simulated is labelled, configured ≠ verified. Outcomes: Suggested → Attempted → engineer-confirmed Verified successful/Failed/Inconclusive. See `../HANDOFF_REPORT.md`.

```
Browser (dist/, no secrets, session token in sessionStorage)
   │  same-origin /api
FastAPI (app.py → recallops/main.py) — local laptop first
   │  agent logic, guardrails, redaction, TF-IDF mock, benchmark
   ├──► SQLite file (ATHRIX_DB_PATH, default athrix.db)
   │    structured records + auth; organisation-scoped queries
   └──► Hindsight  (server-side key only, MEMORY_MODE=hindsight)
        per-organisation bank recallops-{organisation_id}
```

**Why local SQLite:** the hackathon is about Hindsight memory, not about
operating a database service. SQLite needs no account, no network and no
dashboard: unzip, run, sign up. The schema and every query live in git
and are unit-tested, records genuinely survive a restart, and backup or
reset is copying or moving one file (app stopped — `deployment.md`).
An earlier hosted-backend design was dropped for exactly this simplicity;
it was not mandatory in the hackathon PDF. The honest limits: one file
means one app instance and demo-scale concurrency, backups are manual,
and no Postgres/`DATABASE_URL` support is implemented (`comparison.md`).

**Why the agent is tested Python:** the diagnosis logic — evidence
thresholds, hypothesis scoring, dangerous-fix guardrails, redaction, the
Hindsight Python client — is unit-tested locally with no network or live
keys. Hindsight is called server-side only; its key never reaches the
browser. SQLite holds structured application records; it is not semantic
experience memory, and the two are never confused in the UI or docs.

**Static UI:** FastAPI serves `dist/` (with a StaticFiles fallback for
older FastAPI). No build step, no framework, no third-party scripts.
Bootstrap is loaded once and reused for dashboard/history/analytics/
Memory Centre lists; analysis, recall and reflect run only on explicit
user action; the UI never polls. That shape keeps the demo responsive
and avoids needless Hindsight calls and credits — there is no external
data-service quota to design around any more.

**Hosting, if ever:** local laptop is primary. Optional hosting needs a
persistent disk for the SQLite file and is untested; serverless hosts
with ephemeral filesystems must not be claimed to persist it. See
`deployment.md`. GitHub is for code submission.

## Structured store (SQLite)

- `ATHRIX_DB_PATH`, default `athrix.db` in the repo root. Created
  on first start; survives restarts; never committed to git.
- Organisations, users, sessions, incidents, notes, actions, structured
  memories, timeline and server-side audit fields (who/when).
- Passwords: pbkdf2 hashes, never plain text. Sessions: only a hash of
  the token is stored.
- Tenant isolation: every read/write is scoped to the signed-in user's
  organisation; another organisation's id is 404, never 403.
- Idempotency: stable `client_request_id` per incident/outcome
  submission; a repeat returns the existing record with
  `duplicate: true` instead of a second record.
- Five outcome states, server-enforced transitions: Suggested →
  Attempted → engineer-confirmed Verified successful / Failed /
  Inconclusive. Suggested/Attempted are never retained.

## Modes and honesty

- Structured data has one mode: local SQLite. There is no mock data mode
  and no remote database to configure.
- `MEMORY_MODE=mock`: bannered TF-IDF over the organisation's structured
  memories, NOT Hindsight. `hindsight`: real client, per-org bank,
  server-side key, explicit `memory_unavailable` on failure — no fake
  fallback. Live Hindsight verification was reported PASSED 2026-12-17 on Rehan's laptop (`../evidence/hindsight-live-2026-12-17.md`); re-run on the final demo bank before recording.
- Simulated seed data is labelled simulated everywhere. Memory-off is a
  generic runbook, not a same-LLM ablation (the core summary is
  deterministic local structuring, labelled as such; the optional LLM
  layer is disabled by default).
- Observations in the UI are locally derived from structured outcomes and
  labelled as such; Hindsight consolidated observations are not fetched
  on every bootstrap (latency/credits).
- Browser session token lives only in an HttpOnly SameSite=Strict
  cookie (Secure in production) with CSRF double-submit on mutations;
  JavaScript cannot read it. See `../SECURITY.md`.
- Session memory activity (recall/reflect counts) is process-local and
  labelled as such; structured records and retained-outcome timeline
  events persist in SQLite. A restart proves SQLite persistence — never
  stage it as Hindsight persistence.

## Pages and endpoints

Hash-routed SPA (`dist/api.js` central client, `dist/app.js`,
`dist/styles.css`, no build step): login/signup, overview, new incident,
incident detail, Memory Centre and memory item, history, analytics,
tools (deploy risk/benchmark), settings, help, not-found. Backend
endpoints and the Hindsight retain/recall/reflect mapping are in
`API_CONTRACT.md` (142 routes in the current build — 66 GET, 72 POST,
4 DELETE in `recallops/main.py`; the original 24-route core is
historical). Version identity: the user-facing desktop release is
named **ATHRIX 2.0 (2.0.0)**; the internal API `VERSION` string is
`2.0.0` and the pattern-ML model is
`pattern-ml-2.0.0` — three different identifiers, not interchangeable
in claims (coordinator to align if a single version is intended). Visual layout NOT screenshot-verified (no
browser available).

```mermaid
flowchart LR
  E[Engineer] --> UI[Frontend dist/ - no secrets]
  UI --> API[FastAPI recallops/main.py]
  API --> DET[Deterministic analysis + guardrails]
  API -. optional, disabled by default .-> LLM[Groq LLM recallops/llm.py]
  API --> MEM[Memory provider recallops/memory.py]
  MEM --> HS[Hindsight per-org bank - live verification reported 2026-12-17]
  MEM --> MOCK[Mock TF-IDF - NOT Hindsight]
  API --> DATA[Persistent local SQLite athrix.db]
```

The deterministic core leads; `analysis.llm` is an optional, validated,
evidence-only layer (Groq, default `openai/gpt-oss-120b`, disabled unless
`LLM_MODE=groq` AND `GROQ_API_KEY`, server-side only, fake-transport
tested, no live Groq call from the app). Every response has `X-Request-ID`;
errors carry `request_id`; logs are payload-free JSON. The UI shows
retain reference/timestamp/provider (mock NOT Hindsight; document/bank
only for real Hindsight), recall score components with "Possible lead,
not proof", recurring vs non-repeated reflect traceability, audit
who/when, and honest persistence wording. No deployment or screenshot verification yet; see `../PDF_COMPLIANCE_AUDIT.md`.

## Formal edition

Formal classic light UI (no neon/gradients), SQLite schema v8 (49 tables) with ML and advanced-build tables, and a stdlib Naive Bayes pattern model trained on synthetic templates distinct from seed/benchmark data. See `docs/database.md` and `docs/ml-pattern-model.md`.

## Master platform layer (schema v6)

`recallops/platform.py` holds deterministic module logic (SENTINEL,
DIGITAL TWIN, CHAOS PREDICTOR, DEPLOYMENT GUARD, TEAM BRAIN,
ROOTCAUSE DNA, COST GUARD, COMMANDER, KNOWLEDGE GRAPH, QUALITY
WATCH, AUTOPILOT plan) over stored records; `recallops/platform_store.py`
persists schema-v6 tables (36 total) with organisation isolation.
Hindsight remains the memory/reasoning layer; SQLite is structured
records only. Autopilot orchestrates DETECT→REMEMBER→INVESTIGATE→
PREDICT→SIMULATE→PREPARE→APPROVE→RECOVER→VERIFY→LEARN with human
approval gates and no unrestricted autonomous execution. Full map:
`docs/master-platform.md`.
