# ATHRIX inventory (Role C backend phase, 2026-12-16; current status in final 2026-12-17 update)

Brief: `ATHRIX_Frontend_Complete_BAND_Instructions.pdf`, read in full
(Sections 0,1,4,5,7,9,10,11,12 in particular). Repo inspected before
editing; existing tests run first: **13 passed** (system Python has no
pytest — an existing local venv with the pinned deps was used; a fresh
`pip install -r requirements-dev.txt` still needs verifying on a clean
machine). Framework kept as-is: FastAPI (`app.py` → `recallops/main.py`),
static `dist/` (no build step), structured records (now persistent local
SQLite — see the update at the end; an earlier hosted-backend design was
dropped as non-mandatory), Hindsight or labelled TF-IDF mock memory. No
live Hindsight/Groq key in the app at that phase; nothing live-tested
then, nothing deployed then, prior versions untouched. (Live Hindsight
verification was later reported 2026-12-17 — see final update.)

## Completed before this phase (protected, still working)

- Auth (signup/login, org per account), tenant isolation (organisation-
  scoped queries, cross-org = 404), bootstrap, bulk seed
  of 78 simulated stories (idempotent), scenario inject + custom incident
  with diagnosis/compare in the create response, evidence-threshold
  diagnosis with do-not-do warnings and honest novel-case behaviour,
  dangerous-fix guardrail (human approval, no auto-execution), deploy-risk
  check, 26-case simulated benchmark, secret redaction, Hindsight provider
  wired (retain/recall/reflect, per-org bank, timeouts) but unverified
  live, mock-memory banners, 13 tests at that phase.
- Frontend: single-page tabs (live incident, compare, deploy risk, memory
  timeline, benchmark) — functional but not the PDF page set. Owned by
  Roles A/B; untouched in this phase.

## Incomplete / missing vs PDF (backend), and what this phase did

| PDF need | Before | Now |
|---|---|---|
| 4.2 environment, severity, occurrence time, reporter, updated time | missing | added, enums/limits in `/api/config`, reporter server-side |
| 4.2/9 duplicate prevention | button-level only | `client_request_id` idempotency |
| 7 validation/length limits | min-length only | full limits, ISO check, clean 422 shape, no input echo |
| 4.3 detail + analysis for existing incidents | create-response only | `GET /incidents/{id}`, `POST …/analysis` |
| 4.3 facts vs hypotheses | implicit in diagnosis | `analysis` mapping; deterministic core, no invented relevance reasons (optional LLM added later, disabled by default) |
| 4.3 notes, attempted actions | missing | notes/actions tables + endpoints, in bootstrap |
| 5 outcome model (5 states) | worked/failed/temporary only | `recallops/outcomes.py`; raw preserved, temporary→Failed |
| 5/10D confirmation flow | any outcome retained | engineer_confirmed + evidence for verified; transitions enforced; suggested/attempted never retained |
| 4.4 Memory Centre recall/reflect | diagnosis-internal only | `/api/memory/recall`, `/api/memory/reflect`; patterns vs interpretation split |
| 4.1/4.4 memory activity | timeline only | persistent retains + labelled process-local session log |
| 4.7 service status | basic health | enriched health + `/api/service-status`, configured vs verified |
| 7/9 error consistency | mixed | one shape; 401/404/409/422/502 + timeouts |
| 12 API documentation | scattered | `docs/API_CONTRACT.md`, this file |
| Branding | RecallOps | ATHRIX title/config/team; package name kept |

## Broken

- Nothing found broken in the backend (13/13 before, 25/25 after).
- Known sharp edges, not regressions: `dist/` still posts the legacy
  outcome without `engineer_confirmed`, so its outcome form will now get a
  clear 422 until Roles A/B rebuild it (deliberate — the confirmation flow
  is a PDF core requirement; the error explains itself). Existing tests
  were updated to send confirmation+evidence.

## Still missing / limitations (honest)

- **Frontend pages** (PDF 4.1–4.8, design system, charts, accessibility,
  responsive): Roles A/B. Backend data for them is in bootstrap + contract.
- **LLM at that phase**: summary/signals were local structuring, labelled. Diagnosis is
  retrieval + transparent scoring; memory-off is a generic runbook, not a
  same-LLM ablation. Superseded in part by the 2026-12-16 update below.
- **Live integrations unverified**: Hindsight thresholds need live tuning
  once the app has its own key; nothing deployed (local laptop primary).
- Session memory activity is process-local (see contract); structured
  records and retained-outcome timeline events persist in SQLite.
- No pagination/filtering server-side: bootstrap returns the org's rows
  (fine at demo scale); UI filters/sorts/paginates client-side.
- No roles beyond owner, no team management/billing/alerts (PDF 4.8: not
  required), no password reset, no incident edit/delete, no preferences
  endpoint. Audit log is written, not exposed (activity view can use the
  timeline). Redactor is a starter, not a compliance product.
- Outcome idempotency: create is idempotent; a repeated confirmed outcome
  on the same action 409s (no longer Attempted), but the direct form can
  be submitted twice deliberately — UI must guard in-flight submits.
- Analytics honesty: seed memories ≠ incidents; fresh orgs have sparse
  incident history; no accuracy/time-saved metrics beyond the caveated
  simulated benchmark.

## Tests

`python -m pytest -q` → **25 passed** (13 existing + 12 new in
`tests/test_athrix.py`): fields/idempotency/analysis, seed mapping,
validation + error shape, notes/actions lifecycle + confirmation,
failed/inconclusive/temporary, dangerous guardrail, tenant isolation on
new routes, mock recall/reflect + novel, empty org + XSS-as-data.
Not tested at that phase: live Hindsight, browser UI (Roles A/B +
integration phase), load behaviour.


## Update 2026-12-16 — Hindsight-focused PDF phase

The phase notes above are historical. Current facts, checked against code
and tests (exact current result in `../PDF_COMPLIANCE_AUDIT.md`):

- Frontend pages listed as missing above were built in later phases:
  login/signup, overview, new incident, incident detail, Memory
  Centre/item, history, analytics, tools, settings, help, not-found.
  Audit tests cover 19 button IDs, 11 forms and 6 delegated
  data-controls, only real `recallops/main.py` routes, no polling, and
  DOM-stub rendering including empty/missing states. No inert control or
  invented endpoint was found. Still blocked: browser screenshots,
  keyboard, screen-reader and visual responsive passes.
- Optional LLM: `recallops/llm.py` (Groq, default `openai/gpt-oss-120b`),
  disabled unless `LLM_MODE=groq` AND `GROQ_API_KEY`; evidence-only
  redacted prompt, strict JSON validation rejecting unknown citations,
  timeout + bounded 429/5xx retry, honest degraded states.
  Fake-transport tests only; no live Groq call.
- Correlation IDs (`X-Request-ID`, `request_id` in errors, payload-free
  JSON log), deterministic `why_relevant`/`missing_evidence`,
  `auto_execute: false`, outcome `client_request_id` idempotency
  (resolving the outcome-idempotency limitation above), audit actor name/email + timestamps, recurring/non-repeated
  reflect arcs with source ids, enriched redacted retained
  text/metadata/provenance (actor email never retained), stable
  `document_id`, invalid-credentials mapping, retain
  reference/timestamp/provider/`is_hindsight`.
- Hard-coded local account removed; no shared credential in `dist/`.
- `scripts/verify_hindsight.py` (refuses without explicit write flag +
  key + base URL; throwaway test bank; refusal guards tested; live run
  later reported PASSED 2026-12-17 — see final update) and synthetic
  `fixtures/two_incident_demo.json`.
- At that date: no live Hindsight/Groq call from the app, no deployment
  claimed here, simulated data labelled, configured is not verified.
  Live Hindsight status superseded by the final update below.

## Update — simplified to local SQLite

The only structured store is now persistent local SQLite
(`ATHRIX_DB_PATH`, default `athrix.db` in the repo root; no account
needed locally): organisations, users, sessions, incidents, notes,
actions, structured memories, timeline and audit fields; pbkdf2
passwords, hashed session tokens, tenant isolation, incident/outcome
idempotency, five server-enforced outcome states, and tested restart
persistence. All pages preserved. `MEMORY_MODE=mock` is bannered TF-IDF,
NOT Hindsight; Hindsight Retain/Recall/Reflect remains the server-side
core, fake-tested and, at that date, blocked live on the app's own key
(later reported verified 2026-12-17 — see final update); optional Groq is
disabled by default. Local laptop demo primary; optional hosting only on
a persistent-disk host, untested (`deployment.md`); no Postgres support
implemented. Historical phase notes above were scrubbed of the dropped
design so nothing stale is presented as current.

## Update 2026-12-17 — live Hindsight verification reported (current status)

Live Hindsight verification was reported PASSED on 2026-12-17 on
Rehan's laptop (VS Code Copilot report; not run in this workspace;
redacted record `../evidence/hindsight-live-2026-12-17.md`, no
keys/secrets): throwaway bank `recallops-verify-test-edc006b7`, both
synthetic Retains `is_hindsight=True`, Recall verified rank 1 score
0.85 + failed rank 3 score 0.5412, Reflect cited records (8.43s),
fresh-process read-only persistence passed, app via `run.bat` with no
mock banner and status "Hindsight (configured)", fresh-org incident
honestly showed no relevant history. Historical "untested live / no
live call" lines above describe their phase and are superseded for
Hindsight only; no live Groq verification is claimed.

Current build facts for content/demo docs: formal classic UI, local
SQLite schema v8 (49 tables), guided symptom intake in the intake
flow, pattern ML 98.19% synthetic held-out accuracy (caveated, advisory
only), test count (see `../IMPLEMENTATION_REPORT.md` for the final count), simulated seed labelled, bannered mock TF-IDF fallback is
NOT Hindsight. Still pending: re-run + capture on final build/demo
bank, genuine Band AI use, browser QA, demo video, per-member
content, organiser answers, submission.
