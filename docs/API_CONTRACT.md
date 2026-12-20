# ATHRIX API contract (backend phase, Role C)

AI-Powered Self-Learning Incident Intelligence Agent. Team: Dasari Sumith —
Team Leader, Mohammad Rehan Ali, G. Sree Satvik Reddy. Codename RecallOps;
the Python package is still `recallops` (renaming would break Hindsight
bank/document ids and docs for no benefit).

**Current state:** schema v8, 49 tables; **142 routes** (66 GET,
72 POST, 4 DELETE) in `recallops/main.py`. Sections below that say
"still 24 backend routes" or "(schema v5/v6/v7)" describe the phase
that introduced those endpoints and are historical, not current
totals. Version identity: user-facing desktop release **ATHRIX 2.0
(2.0.0)**; internal API `VERSION` is `2.0.0`;
pattern-ML model `pattern-ml-2.0.0` — distinct identifiers, do not
conflate them. Browser sessions are **cookie-only** (HttpOnly session
cookie; the token is not returned to or stored by browser JavaScript);
non-browser API clients use their own credential as documented.
Viewer role is read-only; members cannot export, run Self-Heal
recovery, or seed demo data (admin/owner gates); Autopilot runs
require owner/admin approval before steps complete; redaction
endpoints are typed/validated like every other endpoint. Bootstrap
and export responses are capped (bounded rows, truncation reported).

Examples below were captured from the actual code and trimmed; the
structured store is persistent local SQLite (`data_mode: "sqlite"`,
`ATHRIX_DB_PATH`, default `athrix.db`) and memory examples are
bannered mock TF-IDF unless stated. **Live Hindsight verification was
reported PASSED 2026-12-17 on Rehan's laptop** (synthetic data,
throwaway bank; `../evidence/hindsight-live-2026-12-17.md`); no live
Groq verification is claimed. Mock is never Hindsight. Check `banner`,
`data_mode`, `memory_mode`, `is_hindsight` and show them.

## Rules for the frontend (Roles A/B)

- One central API client. Browser auth is the HttpOnly session cookie
  only (cookie-only for the browser; JavaScript never holds the token),
  with CSRF double-submit on mutations. Passwords are pbkdf2 hashes and
  session tokens are stored hashed in SQLite. No Hindsight/Groq secret
  ever reaches the browser.
- **Never poll.** Load `GET /api/config` + `GET /api/bootstrap` and reuse
  bootstrap for dashboard, history, analytics, Memory Centre lists and
  incident detail basics. Call `/analysis`, `/memory/recall` or
  `/memory/reflect` only on explicit user action / page need — that keeps
  the demo responsive and avoids needless Hindsight calls.
- After a write, update local state from the authoritative response
  (incident/note/action/memory/timeline_event are returned) instead of
  re-bootstrapping where possible.
- All user text is untrusted: backend redacts secrets, but returns text
  as JSON data (e.g. `<script>…` titles verbatim). **Escape everything.**
- No auto-remediation, no command execution, no inert controls.
- Timestamps are ISO-8601 UTC text (`2026-12-16T10:30:00Z`). Incident ids
  are integers (SQLite); memory keys are strings (`INC-1001`,
  `INC-460A5121`). Do not mix them up: `source_incident_id` links a live
  memory to its incident; seed memories have `source_incident_id: null`
  and their own `INC-…` key is the original (simulated) reference.

## Outcome model (PDF 5) — exact

`GET /api/config` → `outcome_states` is the source of truth:

| id | label | where it can exist |
|---|---|---|
| `suggested` | Suggested | action only |
| `attempted` | Attempted | action only |
| `verified_successful` | Verified successful | confirmed action + memory |
| `failed` | Failed | confirmed action + memory |
| `inconclusive` | Inconclusive | confirmed action + memory |

Raw outcome is always preserved next to the mapped state
(`outcome` + `outcome_state` + `outcome_label`):

- `worked → verified_successful`. For the 78 **simulated** seed stories
  this only means the story records that the fix worked:
  `simulated:true`, `confirmed_by_name:null`, `confirmed_at:null`. Label
  them simulated; do not show a verifier.
- `failed → failed`; `inconclusive → inconclusive`.
- `temporary → failed` (never verified; not inconclusive either — the
  evidence establishes it recurred, i.e. it did not resolve the incident,
  the PDF definition of Failed). Show "Failed (raw: temporary)".

Server-enforced transitions: Suggested → Attempted → confirmed state.
`/actions` accepts only suggested/attempted; `/attempted` 409s unless
Suggested; `/outcome` with `action_id` 409s unless Attempted (no
auto-conversion, no Suggested→Verified jump). `/outcome` without
`action_id` is the direct confirmed form (engineer attests attempt +
result in one form; an action record is created in the confirmed state).

**PDF 10D interpretation:** "Retain only after a valid, verified outcome"
is implemented as *engineer-confirmed outcome record*. Verified
successful, Failed and Inconclusive are all retained, correctly labelled
(PDF 5 requires preserving failed/inconclusive history; only
`verified_successful` means success). Suggested/Attempted are **never**
retained (`retained:false` in those responses).

Confirmation requirements (422 if missing): every confirmed outcome needs
`engineer_confirmed:true`; `verified_successful` additionally needs
non-empty `evidence`. Who/when are recorded server-side from the signed-in
user (`confirmed_by_name`, `confirmed_at`) — never trusted from the client.
`human_approved` is a *separate* dangerous-fix approval (400 if a
dangerous fix/attempt is recorded without it).

## Endpoints

All routes read/write local SQLite only, except the memory column:
Hindsight calls happen only in `MEMORY_MODE=hindsight`.

| Route | Auth | Memory | Purpose |
|---|---|---|---|
| GET `/api/health` | – | – | cheap liveness only (no ML training, no integrity scan, no writes) |
| GET `/api/service-status` | – | – | Settings page |
| GET `/api/config` | – | – | constants, banners, team, states, limits |
| POST `/api/auth/signup` | – | – | account+org, optional 78 seed |
| POST `/api/auth/login` | – | – | HttpOnly session cookie + CSRF cookie (token also in JSON for API clients); throttled |
| POST `/api/auth/change-password` | ✓ | – | verify current, revoke other sessions, rotate |
| POST `/api/auth/revoke-sessions` | ✓ | – | sign out everywhere |
| POST `/api/auth/logout` | ✓ | – | revoke current session server-side |
| POST `/api/auth/mfa/verify` | – | – | second factor for MFA login challenge (TOTP or recovery code) |
| GET `/api/auth/mfa/status` | ✓ | – | MFA enabled? recovery codes remaining |
| POST `/api/auth/mfa/enroll` | ✓ | – | start TOTP enrolment (password confirm; secret shown once) |
| POST `/api/auth/mfa/confirm` | ✓ | – | confirm enrolment code; returns 10 recovery codes once |
| POST `/api/auth/mfa/disable` | ✓ | – | disable MFA (password + code) |
| POST `/api/auth/mfa/recovery-codes` | ✓ | – | regenerate recovery codes (password + code) |
| GET `/api/auth/sso/login` | – | – | OIDC redirect (404 unless SSO configured) |
| GET `/api/auth/sso/callback` | – | – | OIDC callback; sets session cookie or MFA challenge |
| GET `/api/bootstrap` | ✓ | – | everything, org-scoped |
| POST `/api/incidents` | ✓ | recall+reflect | create + diagnosis + compare |
| POST `/api/incidents/inject` | ✓ | recall+reflect | simulated scenario |
| GET `/api/incidents/{id}` | ✓ | – | detail bundle (prefer cached bootstrap) |
| POST `/api/incidents/{id}/analysis` | ✓ | recall+reflect | diagnosis on demand |
| POST `/api/incidents/{id}/notes` | ✓ | – | investigation note |
| POST `/api/incidents/{id}/actions` | ✓ | – | Suggested/Attempted |
| POST `/api/incidents/{id}/actions/{aid}/attempted` | ✓ | – | Suggested→Attempted |
| POST `/api/incidents/{id}/outcome` | ✓ | retain | confirmed outcome |
| POST `/api/memory/recall` | ✓ | recall | Memory Centre recall |
| POST `/api/memory/reflect` | ✓ | recall+reflect | Memory Centre reflect |
| POST `/api/deploys/risk-check` | ✓ | recall | proactive risk |
| GET `/api/benchmark` | ✓ | 26× recall/reflect in Hindsight mode | simulated benchmark |
| POST `/api/seed-demo` | admin/owner | – | idempotent bulk seed; members/viewers cannot seed |
| GET `/api/ml/model` | ✓ | – | pattern-model metadata + synthetic metrics |
| POST `/api/ml/predict` | ✓ | – | advisory pattern prediction |
| GET `/api/incidents?limit&offset&status` | ✓ | – | paginated, newest first |
| GET `/api/memories?limit&offset` | ✓ | – | paginated, oldest first |

### GET /api/service-status (also inside /api/config; /api/health is cheap liveness only)

Configured ≠ verified. This request really checks the local SQLite file
(an unreadable database is an honest 503) but probes nothing remote, so
in Hindsight mode memory `verified` is `null` with an explanatory note;
never render that as "connected". A successful recall/reflect/retain is
the verification.

```json
{"ok": true, "product": "ATHRIX", "codename": "RecallOps",
 "version": "2.0.0", "data_mode": "sqlite", "memory_mode": "mock",
 "backend": {"status": "up", "verified": true, "note": "This response itself is the check."},
 "data": {"mode": "sqlite", "configured": true, "verified": true,
          "note": "Real persistent local SQLite database, checked by this request. Structured records survive a backend restart; it is not a substitute for Hindsight memory."},
 "memory": {"mode": "mock", "configured": true, "is_hindsight_mode": false,
            "verified": true, "note": "Local mock TF-IDF — NOT Hindsight."},
 "llm": {…}}
```

### GET /api/config

`product, codename, title, team[{name,role}], version, data_mode,
memory_mode, is_hindsight, service_status, outcome_states[{id,label,
meaning}], environments, severities, field_limits, banner, simulated_data,
services, scenarios, deploy_examples, baseline_label, llm`.
Use `environments`/`severities`/`field_limits` to build forms — do not
hard-code different values. There are no theme/preference settings
endpoints; do not add unbacked controls (a purely local display preference
must be labelled local if Roles A/B add one).

### Auth

`POST /api/auth/signup` `{name, email, password (≥12, not a common password), org_name,
seed_demo=true}` → `{token, user{id,name,email,role,organisation_id},
organisation{id,name,created_at_text}, seed{created,skipped}|null,
seed_note}`. `POST /api/auth/login` `{email,password}` → same minus seed.
There is no hard-coded local account: sign up a fresh organisation locally (optional simulated seed).

### GET /api/bootstrap

Keys: `user, organisation, memories[], incidents[], notes[], actions[],
timeline[] (newest first), observations, memory_stats{total, arc_count,
by_outcome_state, simulated}, memory_activity`.

- Dashboard/history/analytics: derive counts client-side from
  `incidents` (status `open|resolved`, severity, service, environment,
  `created_at_text`/`occurred_at`/`updated_at_text`), `memories` and
  `actions` (outcome distribution: actions give suggested/attempted +
  confirmed live states; memories give seed+live confirmed states — say
  which population a chart shows, never blend silently). "Requiring
  attention" is not a backend field: define it visibly, e.g. open +
  critical/high, or omit. Seed memories are **not** incidents — incident
  volume over time from `incidents` will be sparse in a fresh org; a
  memory timeline must be labelled simulated memories.
- `observations` are local derivations, `is_hindsight:false` — keep label.
- `memory_activity`: `persistent_retains[]` (real timeline events from
  confirmed outcomes; seed bulk-load is not activity), `session[]` +
  `session_counts` (genuinely tracked recall/reflect/retain, but
  **process-local** — resets on restart; render the
  `note`), `note`.

Incident row (actual):

```json
{"id": 1, "organisation_id": 1, "created_by": 1, "created_by_name": "Demo Engineer",
 "scenario_id": "custom", "arc": "", "service": "Payments",
 "title": "Checkout pool exhausted",
 "symptoms": "Checkout requests time out waiting for a database connection; idle sessions keep climbing.",
 "description": "…same unless both sent…", "environment": "production",
 "severity": "critical", "occurred_at": "2026-12-16T10:30:00Z",
 "client_request_id": "9f2c1a4e-demo-0001", "recent_change": "No deploy today",
 "logs": ["ERROR pool 200/200"], "status": "open",
 "created_at_text": "2026-12-16T16:21:23Z", "updated_at_text": "2026-12-16T16:21:23Z"}
```

Memory row: `id (INC-…), arc, service, title, symptoms, recent_change,
fix_attempted, outcome (raw), outcome_state, outcome_label, recurrence,
root_cause, recommended_fix, first_check, severity, environment (null on
seed), evidence, confirmed_by_name, confirmed_at, source_incident_id,
occurred_at, simulated, source (seed|seed-noise|live-outcome)`.
Timeline row: `id, organisation_id, user_id, incident_id (null on old
rows), kind, title, detail, event_at`. Kinds: `incident, note,
action_suggested, action_attempted, memory_retained, belief_corrected`.

### POST /api/incidents

```json
{"service": "Payments", "title": "Checkout pool exhausted",
 "description": "Checkout requests time out…", "environment": "production",
 "severity": "critical", "occurred_at": "2026-12-16T10:30:00Z",
 "recent_change": "No deploy today", "log_excerpt": "ERROR pool 200/200\nWARN …",
 "client_request_id": "<uuid per form attempt>"}
```

- `service` = affected component. `description` or legacy `symptoms`
  (at least one; both stored). `logs: string[]` and/or `log_excerpt`
  (split on lines). Enums/limits from `/api/config`; environment/severity
  default `unspecified` (the form should still ask). `occurred_at`
  optional ISO-8601. Secrets redacted server-side before storage.
- **Idempotency:** send a stable `client_request_id` (8–100 chars) per
  form submission and reuse it on retry. Same org + same id → existing
  incident, `duplicate:true`, no new record/timeline. Also disable the
  button in flight.
- Response: `{incident, duplicate, timeline_event|null, diagnosis,
  analysis, compare{memory_off, baseline_label}}`.
- `POST /api/incidents/inject` `{scenario_id, client_request_id?}` —
  simulated scenario (`environment:"simulated"`, severity `unspecified`),
  same response. Unknown scenario → 404.

`analysis` is the PDF 4.3 mapping — prefer it over raw `diagnosis` for UI:

```json
{"summary": "Checkout pool exhausted on Payments: Checkout requests time out…",
 "summary_source": "local-structuring (deterministic; LLM not used for this summary — not an AI-generated summary; optional LLM leads, if enabled, are separate in analysis.llm)",
 "observed_facts": [{"label": "service", "value": "Payments", "source": "engineer_submitted"}, …],
 "extracted_signals": {"log_lines": 1, "error_lines": 1, "warning_lines": 0,
                       "recent_change_reported": true, "source": "local-structuring…"},
 "has_relevant_history": true,
 "hypotheses": [{"possible_cause": "Connection leak in Payments: …", "arc": "false_fix",
                 "evidence_score": 0.3739, "top_score": 0.398,
                 "supporting_incidents": ["INC-1003", …], "has_worked_fix": true,
                 "meets_evidence_threshold": true,
                 "status": "hypothesis — needs verification, not a confirmed root cause"}],
 "suggestions": [{"action_text": "Check Payments for leaked…", "state": "suggested",
                  "state_label": "Suggested", "first_check": "…", "guardrail": {…}, "note": "…"}],
 "do_not_do": [{"fix": "…", "outcome": "temporary", "outcome_state": "failed", "why": "…", "incident": "INC-1001"}],
 "recalled_memories": [ … ], "confidence": "…", "confidence_reasons": [ … ],
 "retrieval": { … }, "reflect": { … }, "reflect_error": null}
```

The core summary is deterministic: do not label it AI-generated. The optional LLM layer (below) is separate in `analysis.llm`.
`diagnosis.root_cause` is a legacy field name for the top hypothesis — do
not render it as a confirmed root cause; use `analysis.hypotheses`.
Hypotheses may include below-threshold arcs (`meets_evidence_threshold`)
and are present even when `has_relevant_history:false` — in that case show
the honest no-relevant-memory state, not the weak hypotheses as leads.
No relevant memory is a valid result, not an error.

Recalled memory (actual, trimmed): `incident, title, service, environment,
symptoms, root_cause, source_incident_id, outcome, outcome_state,
outcome_label, evidence_note, confirmed_by_name, confirmed_at,
occurred_at, severity, simulated, score, rank, score_components,
relevance{score,rank,score_components,note}, fix_attempted, recurrence,
text`. Relevance = score components only; **do not invent a narrative
reason**. `diagnosis` keys: `memory_used, has_relevant_history, arc,
root_cause, confidence, confidence_reasons, recommended_fix, first_check,
do_not_do, evidence, hypotheses, diagnostic_steps, reflection, reflect,
citations, reflect_error, retrieval, guardrail, memory_mode, latency_ms`.

### Detail / analysis

`GET /api/incidents/{id}` → `{incident, notes[], actions[], timeline[],
retained_memories[]}` (all filtered to the incident). `POST
/api/incidents/{id}/analysis` → that bundle + `{diagnosis, analysis,
compare}`. The incident's own retained outcome is excluded
from its recall pool. Other org / missing → 404 (never 403, no leak).

### Notes and actions

`POST …/notes` `{note}` → `{note{id,incident_id,created_by,
created_by_name,note,created_at_text,…}, incident, timeline_event,
organisation_id}`.

`POST …/actions` `{action_text, state:"suggested"|"attempted",
source:"engineer"|"ai_suggestion", human_approved:false}` →
`{action, incident, timeline_event, organisation_id, retained:false,
guardrail{dangerous,dangers,auto_execute:false,human_approved}}`.
Action row (actual): `id, incident_id, action_text, state, state_label,
source, dangerous, created_by, created_by_name, attempted_by_name,
attempted_at, confirmed_by_name, confirmed_at, evidence, memory_key,
created_at_text, updated_at_text, organisation_id`.

`POST …/actions/{aid}/attempted` body optional `{human_approved}` →
same shape, `retained:false`. Dangerous stored actions need
`human_approved:true` (400 otherwise); non-Suggested → 409.

### POST /api/incidents/{id}/outcome

```json
{"fix_attempted": "Close leaked connections",
 "outcome_state": "verified_successful", "root_cause": "Connection leak",
 "engineer_confirmed": true, "evidence": "Idle sessions flat 1h",
 "action_id": 1, "recurrence": "", "human_approved": false}
```

Legacy `outcome:"worked"|"failed"|"temporary"|"inconclusive"` accepted
instead of `outcome_state` (both sent must agree). `root_cause` optional
(inconclusive may not have one). Response: `{memory, incident, action,
timeline_event, organisation_id, retain{retained,provider,is_hindsight,…},
retained:true, guardrail}`. In mock mode `retain.provider` is
`"mock (no Hindsight retain)"` — show it. Verified → incident `resolved`;
failed/inconclusive → stays `open`. If Hindsight retain fails after the
data write: 502 explaining the outcome **was** saved (do not resubmit the
outcome blindly; see message).

### Memory Centre

Retain area = bootstrap `memories` (filter `source:"live-outcome"` for
live retains; seed = simulated bulk-seeded) + `memory_activity`.
`POST /api/memory/recall` `{query, service?, limit=8 (1–12)}` →
`{query, service, provider, is_hindsight, label, memories_in_bank,
thresholds{evidence_threshold,min_top_score,note}, results:[recalled
memory + meets_min_top_score]}`. This is the provider's raw
ranking: candidates, not all relevant — say so; empty bank → `[]`.

`POST /api/memory/reflect` `{query?}` (default question provided) →
`{query, provider, is_hindsight, memories_in_bank, simulated_memories,
observed_patterns{source, recurring_arcs[{arc,memories}], by_service,
by_outcome_state, by_raw_outcome}, interpretation{text, source,
is_hindsight, label, based_on[], note}}`. Patterns are local
counts (not Hindsight, not causation); interpretation is provider free
text as-is. Mock mode does **not** synthesise an interpretation — render
its note, do not dress the mock text up as insight. Hindsight reflect is
prompted to separate observed patterns from interpretations, but the text
is not parsed, so keep it in the interpretation panel.

### Deploy risk / benchmark / seed

Unchanged shapes. `POST /api/deploys/risk-check` `{service, change}` →
`{has_relevant_history, risk_level, verdict, reasons, linked_incidents,
evidence, pre_checks, do_not_do, retrieval, guardrail, …}`.
`GET /api/benchmark` → simulated 26-case report with caveats in `note`
(quote them with any number). `POST /api/seed-demo` → `{created, skipped}`.

## Errors — one shape

`{detail, error_type, retryable, …}`. Validation adds
`errors:[{field,message,type}]` and never echoes submitted input:

```json
{"detail": "Validation failed — check the highlighted fields.",
 "error_type": "validation", "retryable": false,
 "errors": [{"field": "severity",
             "message": "Input should be 'critical', 'high', 'medium', 'low' or 'unspecified'",
             "type": "literal_error"}]}
```

| Status | Meaning |
|---|---|
| 400 | dangerous fix/attempt without `human_approved`; duplicate account email |
| 401 | missing/bad token, bad login |
| 404 | unknown scenario/incident/action **in your organisation** |
| 409 | illegal outcome transition |
| 422 | validation, missing confirmation/evidence, log limits |
| 502 | memory provider failure (`error_type:"memory_unavailable"`, `operation`) |
| 503 | local SQLite busy (`retryable:true`), corrupt or unavailable — nothing invented |

Timeouts: SQLite is a local file (busy/corrupt/unavailable is an honest
503, writes are transactions); Hindsight timeout + bounded retries in
`recallops/memory.py`. Frontend should add
its own fetch timeout/abort and stale-response guard, preserve form data
on failure, and never show success before the backend confirms.

## Data vs memory (do not confuse them)

| | Structured data | Experience memory |
|---|---|---|
| Always | local SQLite (`data_mode: "sqlite"`), persistent, tenant-isolated | — |
| Mock | — | bannered TF-IDF, `is_hindsight:false`, retain is a no-op label |
| Real | — | Hindsight per-org bank, server-side key, retain/recall/reflect wired |

Live Hindsight verification was reported passed 2026-12-17 on Rehan's
laptop (see `../evidence/hindsight-live-2026-12-17.md`); SQLite restart
persistence is tested locally and is not Hindsight persistence. Seed data is simulated
in both. Custom incidents are engineer-typed (`simulated:false` on their
live memories); scenario incidents are simulated.


## Update 2026-12-16 (Hindsight-focused PDF phase) — new fields

This section is authoritative where it extends the examples above. All
shapes were checked against `recallops/main.py`, `recallops/llm.py`,
`recallops/memory.py`, `recallops/stores.py` and the new tests. No new
routes were added (still 24 backend routes at that phase — historical;
current total is 142, see the current-state note at the top).

- **Correlation IDs:** every response carries `X-Request-ID` (an incoming
  safe value is echoed, otherwise one is generated); every error body
  carries `request_id`. The structured JSON log line contains
  method/path/status/latency/request_id only — never query strings,
  payloads, tokens or secrets.
- **Service status / config:** `llm` appears in `/api/service-status` and `/api/config`:
  `{mode, provider, configured, verified, model, note}`. Nothing remote is
  probed by these requests, so a configured LLM is `verified: null`
  (configured is not verified); disabled/unconfigured is `verified: false`.
- **`analysis.llm`:** `{status, provider, model, summary, leads[],
  missing_evidence[], cited_incident_ids[], note}` where `status` is
  `disabled` (default), `ok`, `unavailable` or `invalid_output`. Disabled
  unless `LLM_MODE=groq` AND `GROQ_API_KEY` are both set server-side
  (default model `openai/gpt-oss-120b`). Evidence-only redacted prompt;
  strict JSON validation rejects the whole output if a cited incident id
  was not in the retrieved evidence. Timeout plus one bounded 429/5xx
  retry by default. Failures degrade inside `analysis.llm` only; the
  deterministic analysis is unchanged. LLM output is leads, never facts.
  Fake-transport tested only — no live Groq call has been made.
- **Deterministic leads:** hypotheses and suggestions carry
  `why_relevant` (from actual retrieved ids/scores/thresholds, not an
  invented narrative) and `missing_evidence[]`; suggestions carry
  `kind: "investigation_lead"`, `supporting_incidents[]` and
  `auto_execute: false`.
- **Outcome idempotency:** `POST /api/incidents/{id}/outcome` accepts an
  optional stable `client_request_id` (8-100 chars) per submission.
  A repeat with the same organisation + source incident +
  `client_request_id` returns the existing memory with `duplicate: true`
  (otherwise `duplicate: false`) instead of a noisy second memory.
  Coded and tested in the SQLite store. A duplicate
  retry deliberately re-runs retain because the stable Hindsight
  `document_id` makes it an upsert.
- **Retain result:** `retain{retained, reference, retained_at, provider,
  is_hindsight, document_id, bank_id, note}`. Real Hindsight (coded,
  fake-client tested, not live): `reference`/`document_id` are the stable
  `recallops-{memory_id}`, `bank_id` is `{prefix}-{organisation_id}`,
  `is_hindsight: true`. Mock: `reference` is local only, `document_id`
  and `bank_id` are `null`, `is_hindsight: false` — mock is NOT Hindsight
  and no memory service was called.
- **Recall:** results keep actual `score`, `rank`, `score_components`,
  outcome label/state, `source_incident_id`, provenance and simulated
  label. A recalled memory is a possible lead, not proof.
  `memory_unavailable` (502) is explicit; there is no fake fallback.
- **Reflect observed patterns:** `observed_patterns.recurring_arcs[]`
  (2+ memories) and `non_repeated_arcs[]` (exactly 1), each
  `{arc, memories, source_memory_ids[], source_incident_ids[],
  outcome_states{}}`, plus `by_service`, `by_outcome_state`,
  `by_raw_outcome`. These are local counts (not Hindsight, not
  causation); provider interpretation stays separate, and mock mode does
  not synthesise an interpretation.
- **Audit who/when (server-side, never client-trusted):** timeline rows
  carry `actor_name`/`actor_email` + `event_at`; incidents and notes
  `created_by_name`/`created_by_email`; actions created/attempted/
  confirmed name+email and timestamps; memories
  `confirmed_by_name`/`confirmed_by_email`/`confirmed_at` and nullable
  `client_request_id`. Actor email is an application audit field only —
  it is never included in retained Hindsight text or metadata.
- **Auth:** the hard-coded local account was removed. Local use is a
  fresh signup; do not document or ship any shared credential.

## Formal edition additions

- `GET /api/ml/model` — pattern-model metadata + held-out synthetic metrics (auth).
- `POST /api/ml/predict` — advisory pattern prediction (auth, `auto_execute: false`).
- `GET /api/incidents?limit=&offset=&status=` and `GET /api/memories?limit=&offset=` — paginated lists `{items,total,limit,offset,has_more}`.
- Incident analysis includes `analysis.ml_pattern` (advisory only).
- `/api/service-status` includes database schema/integrity and ML summary.

## Audit fix pass 2026-12-17

- Idempotency keys are payload-bound: same `client_request_id` with a
  different payload is a 409, not a silent duplicate.
- A resolved incident needs `reopen: true` for another outcome (409
  otherwise). `action_id` booleans are rejected.
- Incident create with a failing memory provider returns the saved
  incident with `diagnosis: null` + `diagnosis_error`, not a bare 502.
- Invalid `MEMORY_MODE` / numeric Hindsight env is a configuration
  error reported by health/service-status/config and preflighted
  before writes; it is never reported as verified mock.
- Unknown routes/methods return the one error shape. Pagination
  parameters are strict (422 out of range). Extra body fields are
  rejected. Signup email shape is validated; passwords are never
  whitespace-stripped.

## Advanced build endpoints (introduced at schema v5; current schema v8)

Contract summary in `advanced-features.md`; this section is
authoritative for auth/scopes and error semantics. General rules
unchanged: organisation always derives from the session/API key,
never client input; another organisation's id is 404; mutations need
CSRF double-submit for cookie auth; errors use the one shape
`{detail, error_type, retryable, request_id}`; validation never
echoes submitted input; nothing auto-executes.

Auth key: **session** = signed-in user; role gates are
`viewer < member < admin < owner` (viewer read-only). **api-key** =
organisation API key presented as `Authorization: Bearer <key>` (or
`X-API-Key`), checked against its stored SHA-256 hash, scope,
expiry and revocation on every call. **none** = unauthenticated,
minimal response.

| Route | Auth | Memory | Purpose / notes |
|---|---|---|---|
| GET `/api/ready` | none | – | 200 only if DB reachable + schema current; coarse `{ready, memory_mode, outbox_depth}`; no tenant data/secrets; does not probe Hindsight |
| GET `/api/intelligence/overview` + `GET /api/incidents` | session (viewer+) | – | open incidents sorted by SLA risk; filters assignee/service/severity/workflow |
| POST `/api/incidents/{id}/assign` | session (member+) | – | `{assignee_user_id, reason?}`; assignee must be same-org; timeline+audit; notifies assignee |
| POST `/api/incidents/{id}/escalate` | session (member+) | – | `{reason}` required; raises escalation level/priority per policy; timeline+audit; notifies |
| POST `/api/incidents/{id}/workflow` | session (member+) | – | `{workflow_state}` server-enforced transitions; illegal transition 409; SLA timestamps stamped server-side |
| GET `/api/incidents/{id}/postmortem` | session (member+) | – | draft from structured records only; missing root cause = "not yet determined"; cites ids |
| GET `/api/incidents/{id}/postmortem` | session (viewer+) | – | current draft/published post-mortem or 404 |
| POST `/api/incidents/{id}/postmortem` | session (member+) | – | edit draft sections; published post-mortems are immutable (409; create a correction instead) |
| POST `/api/incidents/{id}/postmortem` | session (member+) | retain or outbox | freezes record; retains lessons (redacted, provenance, stable `document_id`); Hindsight down → 200 with `retain: {queued: true}` + outbox id, never a fake "learned" |
| GET `/api/incidents/{id}/postmortem` | session (viewer+) | – | Markdown download; audited |
| GET `/api/runbooks` | session (viewer+) | – | list with effectiveness summary counts |
| POST `/api/runbooks` | session (member+) | – | `{title, service?, steps[]}` creates version 1 |
| GET `/api/runbooks/{id}` | session (viewer+) | – | runbook + versions + effectiveness |
| PATCH `/api/runbooks/{id}` | session (member+) | – | editing steps creates a new version; old outcomes stay on the version used |
| POST `/api/runbooks/{id}/runs` | session (member+) | – | `{runbook_id, action_id?}` links use to incident/action; outcome credited only on engineer-confirmed outcome |
| GET `/api/runbooks/effectiveness` | session (viewer+) | – | `{verified_successful, failed, temporary, inconclusive, outcome_unknown, evidence:[incident ids], last_verified, last_temporary}` |
| GET `/api/runbooks/effectiveness` | session (viewer+) | – | all runbooks with denominators; small samples flagged |
| GET `/api/intelligence/overview` | session (viewer+) | recall (cached/explicit) | `{recurrence_risk{level,reasons,source_incidents}, blast_radius{upstream,downstream}, similar_graph{nodes,edges[{reason,source}]}, what_changed[{change,at,correlation_note}]}`; insufficient history said plainly |
| GET `/api/services/dependencies` | session (viewer+) | – | declared dependency edges |
| POST `/api/services/dependencies` | session (admin+) | – | `{from_service, to_service, kind?}`; self-edge/cycle handling explicit |
| DELETE `/api/services/dependencies/{id}` | session (admin+) | – | audited |
| POST `/api/ingest/alerts` | api-key `ingest:write` | recall+reflect (as manual create) | `{event_id, service, title, severity, environment, occurred_at?, description, log_excerpt?}`; same org+`event_id`+payload → 200 `duplicate:true` existing incident; same `event_id`, different payload → 409; rate-limited; source/key name recorded; cannot confirm outcomes |
| GET `/api/api-keys` | session (admin+) | – | metadata only (name, prefix/last-4, scopes, expiry, last-used, revoked) — never the secret or hash |
| POST `/api/api-keys` | session (admin+) | – | `{name, scopes[], expires_at?}`; secret returned **once** in this response only |
| POST `/api/api-keys/{id}/rotate` | session (admin+) | – | new secret shown once; old secret revoked immediately (or after a short stated overlap if implemented — response says which) |
| DELETE `/api/api-keys/{id}` | session (admin+) | – | revoke; immediate; audited |
| POST `/api/redaction/preview` | session (member+) | – | typed/validated body; `{text}` → `{redacted_text, masked:[{kind,count}]}`; stores/retains nothing; secret values never returned |
| GET `/api/notifications` | session | – | own notifications, paginated, unread count |
| POST `/api/notifications/{id}/read` | session | – | mark own notification read (other user's = 404) |
| POST `/api/notifications/read-all` | session | – | mark all own read |
| GET `/api/search?q=&type=` | session (viewer+) | – | org-scoped search over incidents/memories/runbooks/post-mortems; labels preserved; paginated |
| GET/POST `/api/saved-views` | session | – | own saved filter sets |
| PATCH/DELETE `/api/saved-views/{id}` | session | – | own views only |
| GET `/api/exports/incidents.csv` · `/api/exports/incidents.json` | session (admin+) | – | org-scoped export, row-capped; members cannot export; CSV cells formula-sanitised; audited; simulated labels included |
| GET `/api/exports/memories.json` | session (admin+) | – | memories with provenance/simulated labels; audited |
| GET `/api/audit?limit&offset&action&actor` | session (owner/admin) | – | read-only audit viewer; paginated; no mutation route exists |
| GET `/api/auth/sessions` | session | – | own live sessions (created, last-seen, IP/device label, current flag); token hashes never returned |
| DELETE `/api/auth/sessions/{id}` | session | – | revoke own session (admin/owner may revoke a member's, audited); immediate |
| GET `/api/organisation/settings` | session (viewer+) | – | `{mfa_required, retention_days, sla_targets}` |
| PATCH `/api/organisation/settings` | session (owner) | – | change settings; audited; enabling MFA-required notifies members |
| POST `/api/organisation/retention/purge` | session (owner) | – | `{dry_run: true}` default reports counts only; `{dry_run: false, confirm: true}` purges structured records past retention; audited; response states Hindsight bank deletion is a separate provider-side step |
| GET `/api/memory/outbox` | session (owner/admin) | – | queued/failed retains with attempts, next retry, last error (redacted) |
| POST `/api/memory/outbox/retry` | session (owner/admin) | retain | retry due/exhausted items now; stable `document_id` upsert; per-item result |

New error semantics: 401 missing/revoked/expired API key (generic,
no oracle about which); 403 authenticated but role/scope
insufficient **within your own organisation** (cross-org remains
404); 409 illegal workflow transition, published-post-mortem edit,
webhook `event_id` payload conflict; 429 webhook/expensive-endpoint
rate limit with `retryable: true`. A queued retain is not an error
and not a success claim: responses carry `retain.queued` explicitly.

## Master platform endpoints (introduced at schema v6)

See `docs/master-platform.md` for the full module map. All endpoints
are authenticated and organisation-scoped; mutations require CSRF
(double-submit) like the rest of the API.

- `GET /api/sentinel`, `POST /api/sentinel/events`,
  `POST /api/sentinel/events/{id}/ack`
- `GET /api/digital-twin`, `POST /api/digital-twin/simulate`
- `GET /api/chaos-predictor`
- `GET /api/deployment-guard`, `POST /api/deployment-guard/assess`
- `GET /api/team-brain?query=`, `POST /api/team-brain/notes`
- `GET /api/rootcause-dna`
- `GET /api/cost-guard`, `POST /api/cost-guard/observations`
- `GET /api/commander`, `POST /api/commander/tasks`,
  `POST /api/commander/tasks/{id}`
- `GET /api/knowledge-graph?query=`
- `GET /api/quality-watch`, `POST /api/quality-watch/checks`
- `GET /api/futureguard/metrics`
- `GET /api/autopilot`, `POST /api/autopilot/runs`,
  `GET /api/autopilot/runs/{id}`,
  `POST /api/autopilot/runs/{id}/approve` (owner/admin),
  `POST /api/autopilot/runs/{id}/steps/complete`

## Enterprise expansion endpoints (introduced at schema v7)

See `docs/enterprise-expansion.md`. Authenticated, org-scoped:
`/api/trust` (+decisions/challenge/outcome), `/api/governance`
(+policies), `/api/shadow` (+observations/evaluate),
`/api/disaster-shield` (+backups/restore-tests), `/api/game-day`
(+sessions/complete), `/api/business-impact` (+profiles),
`/api/drift-watch` (+observations), `/api/router` (+route),
`/api/connect` (+integrations/disconnect),
`/api/time-machine/{incident_id}`, `/api/learning-score`.

## Final trust endpoints (schema v8)

`/api/orchestrator` (+demo-run), `/api/memory-governance`
(+corrections), `/api/zero-trust`, `/api/uncertainty`,
`/api/global-intelligence` (+imports; sharing disabled),
`/api/offline-resilience`, `/api/customer-trust-report`,
`/api/customer-trust-report.pdf`, `/api/demo/start`,
`/api/demo/{id}`, `/api/demo/{id}/control`.
