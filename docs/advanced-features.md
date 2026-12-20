# ATHRIX advanced features

> ATHRIX — AI-Powered Self-Learning Incident Intelligence Agent.
> Team PROJECT-K: Dasari Sumith (Team Leader), Mohammad Rehan Ali,
> G. Sree Satvik Reddy. Codename/package: RecallOps/`recallops`.
> Formal classic UI, human-in-the-loop (`auto_execute: false`),
> Hindsight is the mandatory experience-memory core, and
> `MEMORY_MODE=mock` is bannered TF-IDF — **NOT Hindsight**. Simulated
> seed/demo data is labelled simulated. Test count: see `../IMPLEMENTATION_REPORT.md` for the final count
> (do not quote an older count as current). Pattern ML remains advisory only:
> 98.19% synthetic held-out accuracy across 32 categories, caveated in
> `ml-pattern-model.md` — not real-world accuracy, and not a
> substitute for Hindsight memory.

This document is the feature contract for the advanced build. The
endpoint list here is mirrored, with auth/scopes, in
`API_CONTRACT.md`; the storage contract (schema v8, 49 tables) is in
`database.md`; the memory contract is in `hindsight-use.md`; the
security contract is in `../SECURITY.md`. If the shipped code and this
document disagree, the code wins and this document must be corrected
before anything is claimed publicly.

## The one idea everything hangs off

ATHRIX remembers **consequences**, not just incidents: root causes,
resolution steps, which runbooks actually worked, which fixes failed
or were only temporary, and what post-mortems concluded. Every
advanced feature below either (a) puts that memory in front of the
engineer at decision time, (b) records a new consequence so the next
decision is better, or (c) keeps the system trustworthy while it does
so. Nothing auto-executes a fix. A human decides, applies, and
verifies; ATHRIX recommends, warns, and remembers.

## Feature map

| # | Feature | What it does | Memory link |
|---|---|---|---|
| 1 | Incident command | Assignment, priority, workflow states, SLA clocks (acknowledge / mitigate / resolve targets by severity), escalation when an SLA is breached or about to breach, command board of open incidents | Escalation and assignment events join the incident timeline that a later post-mortem and retain draw on |
| 2 | Post-mortem generator + learning loop | Drafts a blameless post-mortem from the incident record (timeline, actions, outcomes, evidence); a human edits and publishes; publishing retains the lessons into Hindsight | Published post-mortem lessons are retained as experience and recalled for similar incidents |
| 3 | Runbook effectiveness tracking | Runbooks are first-class records; each use against an incident records the engineer-confirmed outcome; effectiveness = verified / failed / temporary / inconclusive counts with the incidents behind them | Runbook outcomes are retained with the incident story, so recall can say "this runbook worked twice, was temporary once" |
| 4 | Recurrence risk | For a new/open incident, how likely this failure mode is to recur, from prior similar incidents, their outcomes, and time since last occurrence — shown with reasons, never a bare invented percentage | Computed from recalled/structured outcome history |
| 5 | Blast radius / dependencies | Service dependency graph (declared by the team); for an incident, the upstream causes and downstream services at risk | Cross-service arcs in memory (e.g. Payments leak exhausting the Database pool) are surfaced against the graph |
| 6 | Similar-incident graph | Incidents/memories linked by shared service, root cause, runbook, or recalled similarity, with the reason for each edge | Edges cite the memories they came from; no edge without a source |
| 7 | What-changed | Recent changes (deploys, config, dependency) recorded against services, correlated in time with the incident start — correlation labelled as correlation | Recent-change text is part of the retained story, as before |
| 8 | Webhook ingestion (API key) | External alerting tools POST incidents with a scoped API key; deduplication on the sender's event id / idempotency key so retries and alert storms do not create duplicates | Webhook incidents enter the same recall/analysis path as manual ones |
| 9 | Log redaction preview | Paste logs, see exactly what will be redacted before anything is stored or retained; preview stores nothing | Redaction runs again server-side on save/retain — preview is a view, not the control |
| 10 | Notifications | In-app notifications for assignment, escalation, SLA breach, outcome recorded, post-mortem published, outbox retry exhausted | — |
| 11 | Saved views + search | Full-text-ish search over incidents/memories/runbooks/post-mortems; saved filter views per user | Search results keep simulated/outcome labels |
| 12 | Exports | Incidents/memories/audit as CSV/JSON, post-mortem as Markdown; exports are org-scoped and audited | Exported memories keep provenance and simulated labels |
| 13 | Audit viewer | Read-only, filterable view of the audit trail (who, what, when, request id) for owner/admin | — |
| 14 | Session management | List your live sessions (device/IP/last seen), revoke one or all | — |
| 15 | Org MFA-required + retention | Owner can require MFA for every member and set a retention period; purge is explicit, dry-run first, and audited | Retention purge removes structured records; Hindsight bank contents need the provider-side process in `../SECURITY.md` |
| 16 | Memory outbox (graceful degradation) | If Hindsight is down when an outcome/post-mortem is confirmed, the retain is queued in a local outbox and retried with backoff; the outcome is never lost and never silently dropped | Stable `document_id` makes retry an upsert, not a duplicate |
| 18 | Incident Command Centre | Dashboard summary: actual incidents, SHIELD alerts, SELF-HEAL health, FUTUREGUARD top risk, deploy risk, action items | Actual / predicted / simulated labelled separately |
| 19 | ATHRIX SHIELD | Security posture + Security Monitor: suspicious vs confirmed alerts, MFA, sessions, API keys (Settings) | Verified security outcomes retained; secrets backend-only |
| 20 | ATHRIX SELF-HEAL | Measured health Healthy/Degraded/Recovering/Unavailable, checks, recovery log, human-approved allowlisted recovery | Recovery outcomes recorded; Hindsight-down retains queue, never faked |
| 21 | ATHRIX FUTUREGUARD | WHAT COULD BREAK NEXT? Risk level, signals, evidence, preventive action, prep checklist, ack + outcome | Predicted from Hindsight history; only verified outcomes retained as learning |
| 22 | Dependency Risk Map | Blast radius with risk level, historical incidents, preventive actions (Intelligence) | Cross-service memory arcs surfaced against the declared graph |
| 17 | Readiness endpoint | `GET /api/ready` for load balancers/monitors: database reachable, schema current, outbox depth — minimal detail, no secrets, no tenant data | Reports memory mode honestly; mock is never reported as Hindsight |

## How each feature works

### 1. Incident command (SLA / assignment / escalation / workflow)

- Workflow states are server-enforced transitions (for example
  `open → acknowledged → mitigating → monitoring → resolved`, plus
  `reopened`), separate from the five outcome states on actions
  (Suggested → Attempted → Verified successful / Failed /
  Inconclusive), which are unchanged.
- Each severity has SLA targets for acknowledge, mitigate, and
  resolve. The clock starts at `occurred_at`/creation, pauses only
  where the workflow says so, and the incident shows time remaining
  or breach amount. SLA state is computed server-side from stored
  timestamps — the browser clock is never trusted.
- Assignment picks a member of the same organisation; reassignment
  and escalation (raise priority/severity, notify the next level)
  are timeline + audit events with actor and reason. Escalation can
  be manual, or triggered when an SLA breach is detected on read/
  write; it never changes the incident's facts, only its command
  state, and it never auto-executes a fix.
- The command board is the open-incident list sorted by SLA risk,
  filterable by assignee/service/severity (and saveable as a view).

### 2. Post-mortem generator + learning loop (explicit)

1. On a resolved (or closed) incident, **Generate post-mortem**
   drafts from structured records only: summary, impact, timeline,
   root cause (only if engineer-confirmed; otherwise "not yet
   determined"), resolution steps, what worked, what failed or was
   temporary, runbooks used and their outcomes, follow-up actions.
   The draft cites incident/action/memory ids. It invents nothing:
   missing sections say so.
2. A human edits the draft. Generation is a starting point, not the
   record; the optional LLM layer, if ever enabled, is leads-only
   and never a source of facts (unchanged rule).
3. **Publish** freezes the post-mortem, records who published it,
   and retains the lessons into Hindsight as an experience story
   (root cause, resolution steps, runbook outcomes, "do not repeat"
   items), redacted, with provenance metadata. If Hindsight is
   unavailable, the retain goes to the outbox (feature 16) and the
   UI says "published; memory retain queued", not "learned".
4. The loop closes at the next similar incident: Recall surfaces the
   post-mortem lesson alongside the original incident, Reflect can
   cite it, and the recommendation guardrail treats a fix the
   post-mortem marked failed/temporary as a Do-NOT, exactly like a
   failed outcome.

That is the PDF requirement in working form: ATHRIX *learns from
post-mortems* because publishing one changes what the next incident
is warned about — demonstrably, on screen.

### 3. Runbook effectiveness tracking (explicit)

- A runbook is a named, versioned set of steps owned by the
  organisation (title, service scope, steps, owner). Editing steps
  creates a new version; past outcomes stay attached to the version
  actually used.
- Using a runbook on an incident creates a runbook attempt linked
  to the action/outcome flow: Suggested → Attempted →
  engineer-confirmed Verified successful / Failed / Inconclusive,
  with `temporary` preserved as raw outcome mapping to Failed,
  exactly as for any fix. No outcome, no effectiveness credit —
  an unconfirmed attempt counts as "used, outcome unknown".
- Effectiveness is shown as counts with evidence, e.g. "Verified
  successful 4 · Failed 1 · Temporary 2 · Inconclusive 1 — last
  verified INC-1042, last temporary INC-1037", plus time-to-mitigate
  where recorded. Small samples are labelled small; there is no
  single magic score hiding the denominator.
- The retained incident story names the runbook and its outcome, so
  Hindsight Recall/Reflect can answer "which runbooks worked for
  this failure mode?" from memory, and the local analytics answer
  the same question from structured records. Both views cite the
  incidents behind the numbers.
- A runbook whose recent outcomes are mostly failed/temporary is
  flagged for review; ATHRIX suggests review, a human decides.
  Nothing is auto-deleted or auto-rewritten.

### 4–7. Intelligence: recurrence, blast radius, similar graph, what-changed

- **Recurrence risk** combines: number of prior similar incidents,
  whether their fixes were verified or temporary, and recency. It
  is presented as a level (low/elevated/high) **with the reasons and
  source incidents**, because a precise-looking probability from a
  small simulated bank would be invented precision. No relevant
  history → "insufficient history", not "low risk".
- **Blast radius** walks the declared dependency graph from the
  incident's service: downstream dependents at risk, upstream
  dependencies to check. The graph is team-declared data; ATHRIX
  does not claim to discover dependencies automatically. Memory
  arcs that contradict or extend the graph are shown as evidence,
  not silently merged into it.
- **Similar-incident graph** nodes are incidents/memories; edges
  carry a reason (`same root cause`, `same runbook`, `recalled
  similar, score …`, `same service + outcome`). Every edge is
  traceable to records; simulated nodes stay labelled.
- **What-changed** lists recorded changes for the service and its
  dependencies in a window before the incident, labelled
  "correlation, not causation". A change with a prior bad outcome
  in memory is flagged with that citation.

### 8. Webhook ingestion with deduplication

- `POST /api/ingest/alerts` authenticated by an organisation
  API key with scope `ingest:write` (see `../SECURITY.md` for
  hashing, expiry, rotation). Payload: service, title, severity,
  environment, occurred-at, description/logs, and the sender's
  stable `event_id` (or `Idempotency-Key` header).
- Dedup: same organisation + same `event_id` with the same payload
  returns the existing incident (`duplicate: true`, HTTP 200);
  same `event_id` with a *different* payload is a 409, matching the
  existing idempotency rule. Alert storms therefore create one
  incident with many deliveries recorded, not many incidents.
- Webhook incidents are redacted, org-scoped, rate-limited, and go
  through the same analysis/recall path; source is recorded
  (`source: "webhook"`, key name) so a human can tell machine-filed
  from human-filed. A webhook can create and update command state;
  it can never confirm an outcome — only an engineer can.

### 9. Log redaction preview

`POST /api/redaction/preview` takes text and returns the redacted
text plus a list of what was masked (kind + count, never the secret
value). It stores nothing and retains nothing. The same redaction
runs server-side before storage/retain/LLM regardless of preview —
preview exists so engineers can see, before submitting, that a
pasted log will not leak a key into memory. Pattern redaction can
still miss novel shapes; the UI warning stands (see
`../SECURITY.md`).

### 10–14. Notifications, saved views/search, exports, audit, sessions

- Notifications are in-app records (assignment, escalation, SLA
  breach, outcome, post-mortem published, outbox exhausted),
  per-user read/unread. No email/SMS is claimed unless a provider
  is actually configured and verified.
- Search is org-scoped across incidents, memories, runbooks, and
  post-mortems; saved views store filter sets per user. Labels
  (simulated, outcome state) travel with every result.
- Exports (CSV/JSON/Markdown) are org-scoped, role-gated, and
  written to the audit trail. An export is a copy of company data —
  treat the file accordingly.
- The audit viewer is read-only and owner/admin only; audit rows
  are append-only from the application's side.
- Session list shows your own sessions; revoking one takes effect
  immediately server-side. Owner/admin can revoke a member's
  sessions (audited).

### 15. Organisation MFA-required and retention

- Owner setting `mfa_required`: members without MFA are funnelled
  to enrolment at next login and cannot use the app until enrolled
  (recovery-code path unchanged). Turning it on is audited and
  notifies members.
- Retention: owner sets `retention_days` for structured records.
  Purge is never silent: dry-run reports exactly what would be
  deleted, a human confirms, the purge and its counts are audited.
  Purging SQLite records does not by itself delete Hindsight bank
  memories — that provider-side deletion must be done and verified
  separately, and the UI/docs must say so (see `../SECURITY.md`).

### 16. Memory outbox — Hindsight down must not lose the lesson

Confirmed outcomes and published post-mortems are saved to SQLite
first, in the same transaction as an outbox row describing the
retain. A worker/retry path delivers to Hindsight with bounded
exponential backoff; success records the retain reference on the
memory; exhaustion after the retry budget raises a notification
and stays visible in the outbox view for manual retry. The stable
`document_id` makes redelivery an upsert. While queued, the UI
labels the memory "retain queued — not yet in Hindsight"; recall
results never pretend a queued memory was recalled from Hindsight.
In mock mode there is no outbox delivery to fake: mock retain stays
a labelled local no-op, bannered as before.

### 17. Readiness

`GET /api/ready` returns 200 only when the database is
reachable, schema is at the expected version, and the app can serve
writes; it reports memory mode and outbox depth in coarse form. It
is deliberately boring: no tenant data, no counts that leak
activity, no secrets, no remote probing of Hindsight on every call
(configured ≠ verified, as with service-status). Liveness remains
`GET /api/health`.

## ATHRIX SHIELD / SELF-HEAL / FUTUREGUARD (2026-12-19 naming layer)

One sentence: **Hindsight remembers, ATHRIX SELF-HEAL repairs
recoverable faults, ATHRIX FUTUREGUARD prepares employees for what
could break next, and ATHRIX SHIELD watches security posture** — all
human-in-the-loop, inside the **Incident Command Centre**.

### Incident Command Centre

The dashboard is the Incident Command Centre (`GET /api/command-centre`
summary plus the existing SLA/workflow/notification panels): actual
open incidents, ATHRIX SHIELD suspicious vs confirmed alerts, ATHRIX
SELF-HEAL health, ATHRIX FUTUREGUARD top predicted risk, deploy risk
and human action items. Actual, predicted and simulated are labelled
separately and never blended into one number.

### ATHRIX SHIELD — security posture & Security Monitor (Settings)

`GET /api/shield/status` drives the Settings panel: security posture,
posture checks, Security Monitor alerts classified **suspicious
(not confirmed)** vs **confirmed**, MFA-required/coverage, active
sessions and active API-key count. Secrets stay backend-only; no
secret or key value is ever shown. Response is human-led — alert,
contain, revoke, preserve evidence, notify, retain the verified
outcome — and no critical service is disabled automatically. SHIELD
does not make ATHRIX unhackable; see `../SECURITY.md`.

### ATHRIX SELF-HEAL — health & allowlisted recovery (Command Centre)

`GET /api/selfheal/status` shows measured health as **Healthy /
Degraded / Recovering / Unavailable**, the individual checks, outbox
depth and the recovery log. Buttons are explicit and human-approved:
**Recheck health**, **Retry outbox (human-approved)** and **Run
allowlisted recovery (human-approved)** (`POST /api/selfheal/recover`).
Only allowlisted, reversible repairs are in scope; SELF-HEAL never
deletes data, disables authentication or restarts a critical service
on its own. If Hindsight is down, intake is preserved, memory is
labelled unavailable (never faked as Hindsight) and retains wait in
the retry queue. **No 100% uptime claim** — the panel shows measured
checks, not a promise.

### ATHRIX FUTUREGUARD — WHAT COULD BREAK NEXT? (Command + Intelligence)

`GET /api/futureguard` lists predictions from Hindsight history,
failed/successful fixes, recurrence, dependencies and current
signals. Each prediction shows risk level (**Low / Medium / High /
Critical**), signals, historical evidence, preventive action, an
employee preparation checklist, and a time window only when the data
supports one. **Predicted is not confirmed**, and **no percentage is
invented** — risk is a level with evidence, not a probability.
Employees can **Acknowledge prediction**
(`POST /api/futureguard/ack`) and later record the verified outcome
(`POST /api/futureguard/outcome`: it happened / it did not happen);
only verified outcomes are retained as learning, so false alarms
teach ATHRIX too.

### Dependency Risk Map (Intelligence)

The blast-radius section is the **Dependency Risk Map**
(`GET /api/dependencies/risk-map`): services, databases, APIs, queues
and providers, what depends on what, risk level, historical incidents
and preventive actions. Downstream impact is **potential, not
guaranteed**. If the endpoint reports no rows or fails, the panel
falls back to the Intelligence blast-radius data and labels it as
such — it never invents a map.

## Endpoint contract (summary; authoritative detail in API_CONTRACT.md)

Auth key: **session** = signed-in user (cookie/Bearer) with role
gate where noted; **api-key** = organisation API key with scope;
**none** = unauthenticated, minimal response. All session endpoints
are organisation-scoped; another organisation's id is 404.

| Route | Auth | Purpose |
|---|---|---|
| GET `/api/ready` | none | readiness (db/schema/outbox, coarse) |
| GET `/api/intelligence/overview` + `GET /api/incidents` | session | open incidents by SLA risk |
| POST `/api/incidents/{id}/assign` | session (member+) | assign/reassign |
| POST `/api/incidents/{id}/escalate` | session (member+) | escalate with reason |
| POST `/api/incidents/{id}/workflow` | session (member+) | workflow transition |
| GET `/api/incidents/{id}/postmortem` | session (member+) | draft from records |
| GET `/api/incidents/{id}/postmortem` | session | current post-mortem |
| POST `/api/incidents/{id}/postmortem` | session (member+) | edit draft |
| POST `/api/incidents/{id}/postmortem` | session (member+) | publish + retain lessons (or outbox) |
| GET `/api/incidents/{id}/postmortem` | session | Markdown export |
| GET `/api/runbooks` · POST `/api/runbooks` | session / member+ | list / create runbook |
| GET `/api/runbooks/{id}` · PATCH `/api/runbooks/{id}` | session / member+ | read / new version |
| POST `/api/runbooks/{id}/runs` | session (member+) | record runbook use |
| GET `/api/runbooks/effectiveness` | session | outcome counts + evidence |
| GET `/api/runbooks/effectiveness` | session | all runbooks, ranked with denominators |
| GET `/api/intelligence/overview` | session | recurrence, blast radius, similar, what-changed |
| GET `/api/services/dependencies` · POST · DELETE `/{id}` | session / admin+ | dependency graph |
| POST `/api/ingest/alerts` | api-key `ingest:write` | ingest + dedup |
| GET `/api/api-keys` · POST `/api/api-keys` | session (admin+) | list (metadata) / create (secret shown once) |
| POST `/api/api-keys/{id}/rotate` · DELETE `/api/api-keys/{id}` | session (admin+) | rotate / revoke |
| POST `/api/redaction/preview` | session | preview masking; stores nothing |
| GET `/api/notifications` · POST `/api/notifications/{id}/read` · POST `/api/notifications/read-all` | session | notifications |
| GET `/api/search?q=` | session | org-scoped search |
| GET/POST `/api/saved-views` · PATCH/DELETE `/api/saved-views/{id}` | session | saved views (own) |
| GET `/api/exports/incidents.csv` · `/api/exports/incidents.json` · `/api/exports/memories.json` | session (admin+ for memories/audit) | exports, audited |
| GET `/api/audit` | session (owner/admin) | audit viewer, paginated/filterable |
| GET `/api/auth/sessions` · DELETE `/api/auth/sessions/{id}` | session | list/revoke sessions |
| GET/PATCH `/api/organisation/settings` | session / owner | MFA-required, retention, SLA targets |
| POST `/api/organisation/retention/purge` | session (owner) | dry-run by default; confirm to purge |
| GET `/api/memory/outbox` · POST `/api/memory/outbox/retry` | session (owner/admin) | queued retains, manual retry |
| GET `/api/command-centre` | session | Incident Command Centre summary (actual/predicted/simulated separate) |
| GET `/api/shield/status` | session | ATHRIX SHIELD posture, suspicious vs confirmed alerts, MFA/sessions/API keys |
| GET `/api/selfheal/status` | session | ATHRIX SELF-HEAL state, checks, recovery log, outbox |
| POST `/api/selfheal/recover` | session (human-approved) | allowlisted reversible recovery only |
| GET `/api/futureguard` | session | ATHRIX FUTUREGUARD predictions with signals/evidence/checklist |
| POST `/api/futureguard/ack` | session | acknowledge a prediction |
| POST `/api/futureguard/outcome` | session (human-confirmed) | record verified outcome (happened / did not happen) |
| GET `/api/dependencies/risk-map` | session | Dependency Risk Map / blast radius with risk + preventive actions |

## Generic comparison (no invented competitor claims)

This is a capability-shape comparison against *categories* of tools,
not a claim about any named product's current features or pricing.
Named-product comparisons would need dated, sourced verification
before publication; none is asserted here.

| Capability | Generic ticketing / ITSM | Generic alerting / on-call | Generic AI chat assistant | ATHRIX |
|---|---|---|---|---|
| Records incidents, assignment, SLA | Yes, core purpose | Partial (alerts, escalation) | No durable record | Yes (incident command) |
| Remembers which fixes worked/failed/temporary | Only if someone writes and finds it | No | Only within a conversation, unverified | Yes — outcome-labelled Hindsight memory, cited |
| Warns before repeating a failed fix | No | No | May suggest it again | Yes — Do-NOT guardrail from memory |
| Runbook effectiveness from confirmed outcomes | Runbooks stored; outcomes rarely linked | Runbook links in alerts | No | Yes — counts with incident evidence |
| Post-mortem lessons change future recommendations | Document stored; retrieval is manual | No | No | Yes — publish retains lessons; recall warns |
| Says "no relevant history" instead of guessing | N/A | N/A | Often answers anyway | Yes — evidence threshold, tested |
| Human confirms every outcome; nothing auto-executes | Human workflow | Human ack | N/A | Yes — server-enforced |
| Self-hostable, local-first, inspectable | Varies | Varies | No | Yes — local SQLite + Hindsight, formal UI |

The honest differentiator is narrow: outcome memory with citations
and a learning loop, inside a formal incident workflow — not "AI
that fixes outages".

## Demo flow — 60 seconds

Pre-seeded simulated org, labels visible, memory mode stated.

1. (0–10s) Webhook incident arrives (or inject): "Checkout hanging"
   — point at assignment + SLA clock starting. "Machine-filed,
   deduplicated, already owned."
2. (10–30s) Diagnosis: Do-NOT box — "Restarting the database was
   temporary in INC-1001." Point at runbook effectiveness:
   "This runbook: verified twice, temporary once — here's the
   evidence."
3. (30–50s) Apply the verified fix path, engineer confirms
   Verified successful with evidence. "Only now does it learn."
4. (50–60s) Publish the generated post-mortem in one click; show
   the retain reference (or "queued" if demonstrating the outbox).
   "The next on-call inherits the lesson, including what failed."

## Demo flow — 3 minutes

1. (0:00–0:30) Incident Command Centre: open incidents by SLA risk,
   SELF-HEAL health and FUTUREGUARD top predicted risk; assign
   the checkout incident, show the acknowledge clock. Simulated
   label + memory mode stated up front.
2. (0:30–1:00) Intelligence panel: FUTUREGUARD WHAT COULD BREAK
   NEXT? (predicted, not confirmed), recurrence risk with reasons,
   Dependency Risk Map blast radius (Payments → Database → Orders), what-changed
   (recent deploy, labelled correlation), similar-incident graph
   edge to INC-1001/INC-1002.
3. (1:00–1:40) Diagnosis + memory: recalled outcomes, Do-NOT
   restart, runbook effectiveness counts with denominators.
   Memory Off comparison (labelled generic runbook) if time.
4. (1:40–2:15) Record outcome live: Suggested → Attempted →
   Verified successful with evidence; runbook attempt credited;
   retain reference shown.
5. (2:15–2:45) Generate post-mortem from the record, edit one line,
   publish; show the lesson retained. Submit the differently
   worded follow-up incident and show the post-mortem lesson
   recalled as a warning/lead.
6. (2:45–3:00) Close on honesty: simulated data, human-in-the-loop,
   pattern ML advisory at 98.19% synthetic held-out across 32
   categories (caveated), test count (see `../IMPLEMENTATION_REPORT.md` for the final count), mock is never
   Hindsight. "We don't remember incidents. We remember which
   fixes failed — and which runbooks worked."

Full word-for-word scripts, including the webhook-dedup and
SLA/command beats, are in `demo-scripts.md`.

## Honest limits of the advanced build

- One SQLite file, one app instance, demo-scale concurrency.
  Readiness/outbox make failure visible; they do not make ATHRIX
  highly available. No "never crashes" claim — see
  `../SECURITY.md`.
- Dependency graph and SLA targets are team-declared; wrong input
  gives wrong blast radius/SLA. Recurrence risk is only as good as
  the outcome history; a fresh org has insufficient history and
  must say so.
- Notifications are in-app unless a provider is configured and
  verified. Webhook senders must protect their API key; a leaked
  key can file incidents (rate-limited, audited, revocable) but
  cannot confirm outcomes or read data with an `ingest:write`
  scope.
- SHIELD/SELF-HEAL/FUTUREGUARD are a naming + panel layer over the
  backend endpoints listed above: no 100% uptime, no unhackable
  claim, no guaranteed prediction, no invented percentage.
  Suspicious ≠ confirmed; predicted ≠ confirmed; potential
  downstream impact ≠ guaranteed failure.
- Post-mortem generation drafts from records; it does not know
  anything the records do not contain, and a published post-mortem
  is only as true as the human review behind it.

## Implementation report — SHIELD / SELF-HEAL / FUTUREGUARD naming layer

Test count: see `../IMPLEMENTATION_REPORT.md` for the final count (327 was the pre-naming-layer count and 387
the advanced-build count; both historical, neither current).

**Completed (frontend + docs naming layer):**

- Incident Command Centre dashboard heading/nav and live-summary
  panel (`GET /api/command-centre`); actual vs predicted vs simulated
  kept separate.
- ATHRIX SHIELD panel on Settings (`GET /api/shield/status`):
  security posture, checks, suspicious vs confirmed Security Monitor
  alerts, MFA, sessions, API-key count; no secret values shown.
- ATHRIX SELF-HEAL panel on the Command Centre
  (`GET /api/selfheal/status`, `POST /api/selfheal/recover`):
  Healthy/Degraded/Recovering/Unavailable, checks, recovery log,
  human-approved Recheck health / Retry outbox / allowlisted recovery.
- ATHRIX FUTUREGUARD "WHAT COULD BREAK NEXT?" panel on Command and
  Intelligence (`GET /api/futureguard`, `POST /api/futureguard/ack`,
  `POST /api/futureguard/outcome`): risk level, signals, historical
  evidence, preventive action, preparation checklist, acknowledge and
  outcome recording, predicted vs confirmed, no invented percentage.
- Dependency Risk Map heading/panel on Intelligence
  (`GET /api/dependencies/risk-map`) over blast radius, with a
  labelled fallback to Intelligence blast-radius data.
- Formal classic styling, XSS-escaped whitelisted fields, loading /
  empty / error-with-retry state per panel, sequential API calls only
  (no polling, no parallel fan-out), static frontend tests for the
  labels and endpoints.

**Partial / pending coordinator verification:**

- Backend endpoints above were added in parallel; the frontend reads
  payloads defensively (aliases, optional fields render "not
  reported"), but a live browser run against the final backend,
  final full-suite count (387), desktop/Windows package,
  GitHub push and deployment pack still need coordinator confirmation.
- Live Hindsight behaviour of FUTUREGUARD learning (Retain of
  verified outcomes, Recall/Reflect evidence) needs the same
  on-laptop live verification as the rest of Hindsight; mock memory
  remains bannered NOT Hindsight.

**Unimplemented / deliberately not claimed:**

- No 100% uptime, no "unhackable", no guaranteed prediction, no
  invented risk percentage, no automatic disabling of critical
  services, no destructive/auth-disabling/deploy/restart action
  without human approval.
- No external paging/chat/cloud integrations, multi-instance HA, or
  certified external penetration test in this layer.

**Remaining risks:** prediction quality depends on confirmed-outcome
history (a fresh organisation must say "not enough history");
dependency data is team-declared, so a wrong map gives wrong blast
radius; one SQLite file / one instance remains demo-scale; security
posture is only as current as the last check; simulated/demo data
stays labelled and must not be quoted as production evidence.
