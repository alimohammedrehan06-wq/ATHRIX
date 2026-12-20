# How ATHRIX uses Hindsight

> ATHRIX — AI-Powered Self-Learning Incident Intelligence Agent. Team: Dasari Sumith (Team Leader), Mohammad Rehan Ali, G. Sree Satvik Reddy. Codename/package: RecallOps/`recallops`. Pages: login/signup, overview, new incident, incident detail, Memory Centre/item, history, analytics, tools, settings, help. Optional Groq LLM layer disabled by default (deterministic local structuring is the core; validated LLM leads only if explicitly enabled, never facts); persistent local SQLite for structured records (no account needed locally); live Hindsight verification reported PASSED 2026-12-17 on Rehan's laptop (see `../evidence/hindsight-live-2026-12-17.md`; not run in this workspace; no live Groq verification claimed); `MEMORY_MODE=mock` is bannered TF-IDF (NOT Hindsight), simulated is labelled, configured ≠ verified. Outcomes: Suggested → Attempted → engineer-confirmed Verified successful/Failed/Inconclusive. See `../HANDOFF_REPORT.md`.

Final-build/demo-bank live proof: `hindsight-live-proof.md` —
**BLOCKED in the build workspace** (no app key there; mock is never
relabelled as live) and pending as a human run on Rehan's laptop.

Submission explanation. Keep it true to the final code: the coordinator should check file names and delete any line the shipped app does not do.

## One sentence

Hindsight is not an add-on in ATHRIX — remove it and the agent goes back to suggesting the restart that already failed. That is visible live in Memory On vs Off.

## Bank design

- **One bank per organisation** (`recallops-{organisation_id}`, fresh organisation/bank for the demo), not one per service, because the useful memory is cross-service: a Payments leak exhausting the Database pool, one dependency breaking Orders and then Auth.
- Tags/metadata scope memories (service, kind, outcome, simulated). Safest demo path: tag everything, recall unscoped by default, and only rely on tag filters you have tested live.
- Local SQLite is **not** memory. It holds the app's structured records (organisations, users/auth, incidents, structured memories, timeline, audit) in `athrix.db` (`ATHRIX_DB_PATH`), linked to Hindsight documents by stable memory key / `document_id` and metadata; tenant isolation is enforced by organisation-scoped queries. There is no remote database and no account needed locally.
- Hindsight is called **server-side only** from the FastAPI app (local laptop first); the key never reaches the browser. Memory Off is a labelled generic runbook — the optional LLM layer is disabled by default and not used here.

## retain — remember consequences, not chats

Each incident is retained as a full story, never raw logs alone:

```text
Incident INC-1002 (simulated) in service Payments.
Symptoms: Database connection pool exhausted again; Payments held idle
database sessions after failed checkout attempts.
Fix attempted: Close database connections on failed checkout paths.
Outcome: worked. Recurrence: did not recur after the leak was fixed.
Root cause: Connection leak in Payments.
Do not repeat: Restarting the database was temporary in INC-1001.
```

- Stable `document_id` per incident, so re-seeding upserts rather than duplicating (per official retain docs).
- Metadata carries incident ID, service, kind, outcome, and `simulated`, so recalled facts map back to a citable record.
- Consistent entity names ("Payments", never three spellings), explicit causal sentences, the outcome word always present: `worked` / `failed` / `temporary`.
- **Corrections are first-class memories.** When a belief changes ("the restart did not fix INC-1001; it returned in two hours"), that correction is retained, not hidden.
- Secrets are redacted before retain. Logs are untrusted text.

Live on stage: recording an outcome retains a new story, the Memory Centre updates, and re-asking changes the answer. That is the learning loop judges can watch.

## recall — trust Hindsight's ranking

- A new incident (service, symptoms, recent change, error signatures — not 200 raw log lines) queries the bank.
- Official docs describe recall as semantic + keyword (BM25) + graph + temporal strategies fused and reranked. Incident response needs all four: reworded symptoms, exact error codes/dependency names, service causality, and "what changed recently?"
- **No keyword gate.** An early starter counted curated keywords and could throw away a correct semantic match; that was removed. Hindsight's order is preserved, and a transparent evidence threshold (scores shown in the payload/UI) decides only whether relevant history exists at all.
- Facts that cannot be mapped to a structured record are not cited as evidence, because we cannot show an outcome we do not have. If live recall looks empty, check this mapping first.

## reflect — answer with citations

- Reflect is called with facts requested (`include_facts=True` in the adapter), and both the answer text and its `based_on` citations are shown in the UI.
- If reflect fails or times out after recall succeeded, the UI shows the recalled evidence plus an honest "reflection unavailable" note. It never invents reflection text and never silently falls back to mock memory.
- Observations: Hindsight consolidates facts into evidence-grounded beliefs in the background (per official docs). Only show a real observation from your bank, verbatim, with source facts. If none has consolidated yet, show the correction memory and say so. **Never fake an observation.**

## Mission, directives, disposition (verify before claiming)

Draft bank configuration — only claim this in the demo if you actually set it via the current docs/UI and can show it:

- Mission: "I am the incident memory for a software engineering team. I prioritise root causes, fix outcomes, recurrences, and recent changes. I care more about preventing a repeated mistake than sounding confident."
- Directives: never recommend a fix memory shows failed/temporary without warning; if there is no relevant history, say so; cite incident IDs; never recommend destructive first steps; separate what memory shows from inference.
- Disposition: skeptical and fairly literal fits incident work — test it, and record what you chose and why.

Exact client signatures for these settings were not verified when this doc was written. Check the official docs, set them in the UI if the API path is unclear, screenshot it, and update this file.

## Our code on top of Hindsight

Deterministic guardrails, because an incident agent you cannot audit should not be trusted:

1. Recommendation cross-checked against recorded outcomes — a failed/temporary fix is moved to the red Do-NOT box.
2. Destructive actions blocked as routine recommendations; human approval always required.
3. Cited incident IDs verified to exist.
4. Confidence shown with reasons (supporting incidents, worked fix on record, contradictions), never a made-up percentage.
5. Evidence threshold protects the novel-incident case: no history means "no relevant history".
6. Timeouts, bounded retries, friendly typed errors. No stack traces, no secrets in logs.

## Mock mode, plainly

Without keys, a local mock memory runs behind a visible banner so the UI can be built. It is lexical, limited, and **not Hindsight**. Mock citations are labelled mock. Fake-client adapter tests do not prove live Hindsight works. The demo, video, and benchmark claims must come from real mode, or be labelled mock/simulated if they do not.

## Official sources (checked 2026-12-16)

- Overview: https://hindsight.vectorize.io/
- Retain: https://hindsight.ai/oss/developer/api/retain
- Recall: https://hindsight.ai/oss/developer/api/recall
- Reflect: https://hindsight.ai/oss/developer/api/reflect
- Quick start: https://hindsight.ai/oss/developer/api/quickstart
- Cloud API integration: https://docs.hindsight.ai/cloud/api-integration/

Re-check before demo day; auth and client details are exactly the kind of thing that changes. Still to verify on the demo bank: observation consolidation timing, tag behaviour in your client version, Cloud limits/credit conditions, mission/directive API signatures, and real-mode evidence thresholds (tune so novel stays below and reworded true matches clear, then record the values here: **[TUNED VALUES]**). One live synthetic Recall is reported above (0.85 / 0.5412); that is not a tuned threshold.

Coordinator check: `recallops/memory.py` `HindsightMemory.ensure_bank()` codes mission+disposition via verified client signature; directives are NOT coded. Live Retain/Recall/Reflect verification was reported PASSED 2026-12-17 on Rehan's laptop (below); mission/disposition/consolidation behaviour in the demo bank still needs checking before claiming it. Stack detail: `architecture.md`; key handling: `setup-keys.md`.


## Update 2026-12-17 — live verification reported

Live Hindsight verification was reported PASSED on 2026-12-17 on
Rehan's laptop (VS Code Copilot report; **not run in this workspace**;
redacted record `../evidence/hindsight-live-2026-12-17.md`, no
keys/secrets): throwaway bank `recallops-verify-test-edc006b7`; both
synthetic Retains (verified + failed) `is_hindsight=True`; Recall of a
differently worded query ranked the verified experience **rank 1,
score 0.85** and the failed experience **rank 3, score 0.5412**;
Reflect cited the records and took **8.43s**; fresh-process read-only
persistence **passed**; the app started via `run.bat` with **no mock
banner** and status **"Hindsight (configured)"**; a fresh-organisation
incident honestly showed **no relevant history**.

Say exactly that — synthetic data, throwaway bank, reported from
Rehan's laptop. Do not upgrade it to production accuracy, demo-bank
quality, or threshold tuning for every paraphrase. Before recording,
re-run the full demo flow (including guided symptom intake) on the
final build/demo bank and capture redacted screenshots. Simulated
seed data stays labelled simulated; mock mode stays bannered TF-IDF,
NOT Hindsight; no live Groq verification is claimed.

## Update 2026-12-16 — exact coded facts and limits (historical live status)

Checked in `recallops/memory.py`, `requirements.txt`, `.env.example` and
`tests/test_hindsight_pdf_backend.py`. At that date no live call had
been made; that status is superseded by the 2026-12-17 update above.

- Deployment choice in the template: Hindsight Cloud
  (`HINDSIGHT_BASE_URL=https://api.hindsight.ai` in `.env.example`).
  Code default if the variable is unset is `http://localhost:8888`
  (self-hosted style), so the base URL must always be set explicitly.
- SDK: `hindsight-client==1.3.2`; the API key is passed via the SDK
  `api_key` keyword, server-side only, never to the browser.
- Bank: per organisation, `{HINDSIGHT_BANK_PREFIX}-{organisation_id}`
  (prefix default `recallops`).
- Retain: enriched, redacted, concise experience text + metadata/tags +
  provenance (incident/memory ids, service, environment, outcome state,
  confirmed-by name/time where present; actor email is never retained),
  stable `document_id` upsert, and a result with
  reference/`retained_at`/provider/`is_hindsight`. Mock retain returns a
  local-only reference with null document/bank and is NOT Hindsight.
- Recall: provider ranking preserved, mapped to structured records with
  score components, outcome labels and source links; possible lead, not
  proof. Unavailable/invalid-credentials errors are explicit
  (`memory_unavailable`), never a fake fallback.
- Reflect: provider interpretation kept separate from local observed
  counts; recurring and non-repeated arcs list `source_memory_ids` and
  `source_incident_ids`. Mock does not synthesise interpretation.
- Tests: fake Hindsight client retain/recall/reflect/errors, refusal
  guards for `scripts/verify_hindsight.py`, and a local mock lifecycle
  (289 tests). Fake tests alone did not prove
  live behaviour — the reported 2026-12-17 live run above is the live
  evidence, within its synthetic/throwaway-bank limits. Consolidation,
  tags and mission/disposition behaviour remain to check on the demo bank.
- Optional Groq LLM (`recallops/llm.py`) is disabled by default and
  reasons only over retrieved evidence if enabled; it is not memory and
  not a substitute for Hindsight. No live Groq call has been made.

## Advanced build — post-mortem / runbook retain loop + outbox

Two new retain sources join the confirmed-outcome retain, with the
same rules (redacted, provenance metadata, actor email never
retained, stable `document_id` upsert, simulated labelled):

1. **Published post-mortem lessons.** Publishing retains a concise
   lesson story: incident identity, confirmed root cause (or "not
   determined"), resolution steps, what worked, what failed or was
   temporary ("do not repeat"), runbooks used with outcomes, and
   follow-ups. Drafts are never retained — only the human-reviewed
   published version. This is how ATHRIX learns from post-mortems:
   the next similar incident's Recall can surface the lesson, and
   the Do-NOT guardrail treats a fix the post-mortem marked
   failed/temporary exactly like a failed outcome.
2. **Runbook outcomes.** The retained incident story names the
   runbook (and version) used and its engineer-confirmed outcome —
   verified successful / failed / temporary / inconclusive — so
   Recall/Reflect can answer "which runbooks worked for this
   failure mode?" from memory. Structured effectiveness counts in
   SQLite (`runbook_runs`) answer the same question with
   denominators and incident evidence; neither view invents a
   score, and an unconfirmed attempt is never retained as success.

### Graceful degradation: the memory outbox

Hindsight being down must not lose a confirmed lesson, and must
never be papered over:

- Outcome/post-mortem publish writes SQLite **first**, in the same
  transaction as a `outbox` row. The API response says
  `retain: {queued: true}` — published/recorded, not yet learned.
- Delivery retries with bounded exponential backoff; success stores
  the retain reference/`document_id`/bank on the memory and clears
  the outbox row. The stable `document_id` makes redelivery an
  upsert, so retry cannot duplicate the memory.
- Exhausting the retry budget notifies owner/admin and leaves the
  item visible in `GET /api/memory/outbox` for manual retry
  (`POST /api/memory/outbox/retry`). Nothing is silently dropped.
- While queued, recall never pretends the memory came from
  Hindsight, and the UI labels it "retain queued — not yet in
  Hindsight". In mock mode there is no delivery to simulate: mock
  retain stays a bannered local no-op, NOT Hindsight.
- Readiness (`GET /api/ready`) reports outbox depth coarsely
  for monitors; it does not probe Hindsight per call
  (configured ≠ verified).

Retention note: purging structured records past the organisation's
retention period does not delete Hindsight bank memories.
Provider-side deletion must be performed and verified separately
before claiming data is gone from memory (see `../SECURITY.md`).
