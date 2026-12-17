# PROJECT-K — PDF compliance audit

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


AI-Powered Self-Learning Incident Intelligence Agent. Team: Dasari Sumith —
Team Leader, Mohammad Rehan Ali, G. Sree Satvik Reddy. Date: 2026-12-16.
Source: `PROJECT_K_Complete_Development_Plan_Hindsight_Focused` PDF, read in
full. Method: repository inspected first (code read-only, docs, tests);
working components kept; only verified gaps were closed by the backend and
frontend workers; this audit re-checked their reports against code/tests and
checked the local suite: **160 passed, 1 warning** (fresh-unzip run for this simplified build). Statuses: **Already implemented / Partially implemented /
Missing / Blocked**.

> Hard honesty line: no live Hindsight or Groq call has been made from
> this app; no bank was created or seeded; no deployment, repo URL,
> screenshot, log or metric was fabricated. Structured records persist in
> local SQLite (tested); that is not Hindsight persistence.
> Mock/simulated/fake is never real Hindsight. An earlier Xano design was
> dropped — not mandatory in the hackathon PDF — in favour of local
> SQLite. A separate Muse Hindsight connection was checked read-only
> (0 banks); that is not this app's integration. Hindsight must not be described as fully integrated
> unless actual Retain, Recall and Reflect calls and real results are shown.

## Rehan's 4-point priority checklist (lead summary)

### 1. Frontend completion audit — Partially implemented (browser pass Blocked)
- Pages/buttons/forms/navigation/loading-error: **Already implemented**
  locally. Audit tests cover 19 button IDs, 11 forms, 6 delegated
  data-controls; no inert control or invented endpoint found; only actual
  `recallops/main.py` routes called; no polling or extra calls; all pages
  DOM-stub rendered including empty/missing states. Evidence:
  `tests/test_hindsight_pdf_frontend.py`
  (`test_every_visible_control_is_wired`, `test_forms_validate_and_states_exist`,
  `test_frontend_calls_only_real_backend_routes`,
  `test_no_polling_or_extra_calls_for_evidence`,
  `test_evidence_llm_errors_and_all_pages_in_dom_stub`), `dist/app.js`,
  `dist/api.js`.
- Evidence surfaces: retain panel (reference/timestamp/provider; mock NOT
  Hindsight; document/bank real-only), Memory Centre source
  links/provenance, recall score components + "Possible lead, not proof",
  reflect recurring vs non-repeated traceability, honest persistence text,
  LLM disabled/unavailable/invalid/ok, settings configured vs verified,
  `why_relevant`/`missing_evidence`, audit who/when, `request_id` in
  errors, `memory_unavailable` with no fake fallback, stable outcome
  `client_request_id`. No shared credential in `dist/`.
- **Blocked:** browser screenshots, keyboard-only, screen-reader and visual
  responsive pass — no browser available. DOM stub is not a browser.

### 2. Backend integration — Already implemented locally (live Hindsight Blocked)
- Actual local FastAPI creation/retrieval/updates/status: **Already
  implemented** and tested (19 routes; validation, auth/tenant rules in
  SQLite, correlation IDs, timeouts/bounded retries, health/degraded states,
  outcome idempotency, audit fields). Evidence: `recallops/main.py`,
  `recallops/stores.py`, `recallops/outcomes.py`,
  `tests/test_hindsight_pdf_backend.py`, `docs/API_CONTRACT.md`.
- Structured data: **Already implemented** — persistent local SQLite
  (`PROJECT_K_DB_PATH`, default `project-k.db`; no account needed),
  pbkdf2 passwords, hashed session tokens, tenant isolation,
  incident/outcome idempotency, five outcome states, audit fields, and
  tested restart persistence (`tests/test_sqlite_store.py`, including a
  fresh process). There is no mock data mode; only memory
  can be mock. One file / one instance, manual backups; no Postgres
  implemented.

### 3. Hindsight RETAIN / RECALL / REFLECT — Partially implemented (live gate Blocked)
- Implemented + fake-tested: separate backend operations in
  `recallops/memory.py`; Cloud template `https://api.hindsight.ai` (code
  default `http://localhost:8888` if unset); `hindsight-client==1.3.2`,
  SDK `api_key` server-side only; per-org bank `{prefix}-{organisation_id}`;
  enriched redacted retained text/metadata/provenance (actor email never
  retained), stable `document_id`, invalid-credentials mapping, retain
  reference/`retained_at`/provider/`is_hindsight` (mock null document/bank,
  NOT Hindsight); provider-ranked recall with score components; reflect
  with traceable local counts. Evidence:
  `test_hindsight_retain_recall_reflect_happy_paths_fake_client`,
  `test_hindsight_offline_timeout_and_invalid_credentials`,
  `test_verify_hindsight_refusal_guards`, `scripts/verify_hindsight.py`.
- **Blocked: no app Hindsight key.** No live Retain/Recall/Reflect,
  ranking/threshold, consolidation or persistence proof exists.
  `scripts/verify_hindsight.py` is UNTESTED LIVE; only refusal guards tested.

### 4. End-to-end lifecycle — Already implemented locally (real-mode Blocked)
- Local lifecycle test: create → retrieve → note → suggested → 409
  Suggested-to-confirmed jump → attempted → failed → duplicate outcome →
  inconclusive → verified → differently worded mock recall → reflect, plus
  failure paths. Evidence:
  `test_e2e_lifecycle_create_retrieve_update_outcomes_recall_reflect`,
  `fixtures/two_incident_demo.json` (synthetic).
- Fresh session recalls, and structured records survive an app restart
  in local SQLite (tested). **Blocked:** the same loop against real
  Hindsight and real Hindsight persistence (no app key). A SQLite restart
  must never be staged as Hindsight persistence.

## Sections 1-3 — product, architecture, Hindsight core

| PDF item | Status | Evidence / note |
|---|---|---|
| Understand: symptoms, environment, impact/severity, timestamps, evidence | Already implemented | `recallops/main.py` incident schema/analysis; `dist/app.js` intake |
| Recall differently worded prior experience | Partially implemented | Mock + fake-client tested; live semantic recall Blocked (no key). Looser mock paraphrase stayed below threshold — recorded in `docs/demo-scripts.md` |
| Assist: evidence-labelled leads, guesses not facts | Already implemented | `why_relevant`, `missing_evidence`, score components, "Possible lead, not proof" |
| Learn: retain confirmed outcome + trail | Partially implemented | Coded + fake/mock tested; live retain Blocked |
| Reflect: patterns, causes, ineffective approaches, gaps | Partially implemented | Recurring/non-repeated traceable counts + provider text coded; live reflect Blocked; mock synthesises no interpretation |
| Humans in control, no autonomous remediation | Already implemented | `auto_execute: false`, guardrails `recallops/safety.py`/`agent.py`, engineer confirmation |
| Frontend / backend / LLM / Hindsight / structured DB / observability layers | Partially implemented | All coded; LLM optional/disabled, Hindsight not live; `docs/architecture.md` |
| Credentials server-side; validate inputs/outputs | Already implemented | Env-only keys, Pydantic limits, strict LLM JSON validation |
| Structured DB not confused with semantic memory | Already implemented | Local SQLite records vs Hindsight bank, labelled separately in UI/docs |
| Logs, request IDs, errors, latency, fixtures, health; no secrets/payloads in logs | Already implemented | `X-Request-ID`, payload-free JSON log test, service-status, `fixtures/` |
| Retain proof: reference + fresh-session persistence | Blocked | Panel/fields ready; no live key. Mock must not be staged as proof |
| Recall proof: different wording, lead not proof | Partially implemented | Local mock proof only |
| Reflect proof: multiple experiences, traceable | Partially implemented | Local counts/fake client only |
| Retained memory contents + quality rules (identity, symptoms, investigation, cause only if verified, actions/outcomes, provenance, failed attempts, redaction, concise) | Already implemented (coded) | `memory_to_text`/`memory_metadata` in `recallops/memory.py`; secret-redaction test; actor email excluded |
| Six-step demo loop | Partially implemented | Script + fixture + local test; live run Blocked |

## Phase 0 — Baseline and repository audit
| Item | Status | Evidence |
|---|---|---|
| Repository URL, branch, current commit | Missing / Blocked | Not a git repository; no URL, branch or commit exists. Git init/push was out of scope |
| Framework, run commands, deployment target | Already implemented | FastAPI + static SPA; `README.md`, `run.sh`/`run.bat`; local laptop primary, optional persistent-disk hosting in `docs/deployment.md` (not deployed) |
| Map pages, routes, services, models, auth, Hindsight | Already implemented | `docs/INVENTORY.md`, `docs/API_CONTRACT.md`, `docs/architecture.md` |
| Identify live/mocked/hard-coded/disconnected/incomplete | Already implemented | This audit; hard-coded local account found and removed |
| Baseline screenshot | Blocked | No browser available; none fabricated |
| Clean local run; known failures | Already implemented | Local suite re-run (160 passed, 1 warning); failures/limits in `HANDOFF_REPORT.md` |
| Exit gate: factual inventory, no rebuild first | Already implemented | Inventory + this audit; working code kept |

## Phase 1 — Frontend completion and integration
| Item | Status | Evidence |
|---|---|---|
| Overview, intake, detail, history, Memory Centre, analytics, settings | Already implemented | `dist/app.js`; DOM-stub page test |
| Every visible action real; no inert/misleading success | Already implemented (local audit) | 19 buttons/11 forms/6 delegated controls; only real routes |
| Loading, empty, success, partial, error states | Already implemented | Frontend tests incl. empty/missing, `memory_unavailable`, LLM states |
| Source, provenance, verification, timestamps | Already implemented | Retain panel, source links, outcome labels, audit who/when |
| Responsive, contrast, keyboard, clear labels | Partially implemented | CSS/contrast/label tests; visual responsive, keyboard and screen-reader browser pass Blocked |
| Exit gate: UI connected to real services | Partially implemented | Real local FastAPI + SQLite yes; live Hindsight Blocked |

## Phase 2 — Backend/API readiness
| Item | Status | Evidence |
|---|---|---|
| Schemas: creation, analysis, updates, transitions, memory, history | Already implemented | `recallops/main.py`, `docs/API_CONTRACT.md` |
| Validation, auth/authorisation, safe errors, correlation IDs | Already implemented (local) | Tenant 404s in SQLite, pbkdf2 passwords, hashed session tokens, one error shape + `request_id` |
| Persist structured records/transitions in app DB | Already implemented | Local SQLite, tested restart persistence, idempotency, five states |
| Keys server-side, env/secrets | Already implemented | `.env.example` placeholders; no secret in `dist/` |
| Timeouts, bounded retries, health, degraded mode | Already implemented | Memory/LLM clients, honest SQLite 503s; service-status configured vs verified |
| Exit gate: complete incident without mock responses | Partially implemented | Real SQLite data yes; real memory requires the app Hindsight key |

## Phase 3 — Hindsight integration (highest priority)
| Item | Status | Evidence |
|---|---|---|
| Deployment, endpoint, auth, SDK version documented | Already implemented | Cloud template, code default noted, `hindsight-client==1.3.2`, `docs/hindsight-use.md` |
| Retain/Recall/Reflect separate operations, tested | Partially implemented | Fake-client tests; live Blocked |
| Stable schema/metadata: ids, service, outcome, provenance | Already implemented (coded) | `recallops/memory.py` |
| Contextual recall, explainable references, uncertainty visible | Partially implemented | Score components/thresholds; live contextual quality unverified |
| Useful privacy-screened experience; prevent duplicates | Already implemented (coded) | Redaction, stable `document_id`, outcome `client_request_id` |
| Unavailable/error explicit; no fake fallback/success | Already implemented | `memory_unavailable`, invalid-credentials mapping, UI states |
| Memory Centre: memories, matches, reflection, source links | Already implemented (UI) | Real retained memories appear only after live retain |
| Exit gate: all three vs real Hindsight, traceable | Blocked | No app key |

## Phase 4 — End-to-end learning workflow
| Item | Status | Evidence |
|---|---|---|
| First incident to verified outcome and retention | Partially implemented | Local mock lifecycle; live retain Blocked |
| Differently worded related incident, relevant recall | Partially implemented | Mock fixture passes; live unverified |
| Failed/inconclusive distinct from success | Already implemented | Lifecycle + outcome tests |
| Reflection links each pattern to sources | Already implemented (local counts) | `source_memory_ids`/`source_incident_ids`; provider text separate |
| Fresh session/restart recall | Partially implemented / Blocked | SQLite structured restart persistence tested; real Hindsight persistence Blocked (no app key) |
| Exit gate: reliable full loop incl. failures | Partially implemented | Local yes; real-mode reliability unproven |

## LLM / reasoning layer
| Item | Status | Evidence |
|---|---|---|
| Parse/summarise/explain/draft without fabricating | Partially implemented | Deterministic core always; optional Groq leads in `recallops/llm.py`, disabled by default, evidence-only redacted prompt |
| Default model / enablement | Already implemented (coded) | `openai/gpt-oss-120b`; only `LLM_MODE=groq` AND `GROQ_API_KEY` |
| Output validation | Already implemented | Strict JSON; unknown citation discards whole output; fake-transport tests |
| Timeout/retry/degraded | Already implemented | Timeout + one bounded 429/5xx retry by default; `analysis.llm` disabled/unavailable/invalid_output/ok; `verified: null` when unprobed |
| Live LLM verification | Blocked | No app key; no live Groq call from the app (Muse-side Groq checks got 403 three times, no generation). Memory Off remains a generic runbook, no same-LLM ablation |

## Section 5 — Testing table, row by row
| Test area | Status | Evidence / limits |
|---|---|---|
| Incident intake: valid, incomplete, malformed, oversized | Already implemented | `test_intake_incomplete_malformed_json_and_oversized` + validation tests |
| Hindsight Retain: verified, failed, inconclusive, duplicate | Partially implemented | Local lifecycle + fake client + duplicate idempotency; live retain Blocked |
| Hindsight Recall: exact, paraphrase, related-distinct, irrelevant | Partially implemented | `test_recall_exact_paraphrase_related_distinct_irrelevant_mock` (mock, labelled); live ranking Blocked |
| Hindsight Reflect: repeated + non-repeated, traceable | Partially implemented | `test_observed_patterns_repeated_and_non_repeated_traceable` + fake client; live Blocked |
| Outcome integrity: Suggested → Attempted → verified/failed/inconclusive | Already implemented | 409 jump, confirmation/evidence rules, no auto-verification |
| Service failure: Hindsight offline/timeout/invalid credentials, LLM unavailable, DB unavailable | Already implemented (fakes) | Fake Hindsight/Groq tests, SQLite busy/corrupt 503s; honest degraded, no fake success. Live outages untested |
| Security/privacy: secrets in input, unauthorised, unsafe logs, malformed | Already implemented (local) | Redaction, payload-free log, tenant/unauthorised tests; not a production security audit |
| Persistence: restart + new session | Partially implemented / Blocked | Local SQLite restart + new session tested; real Hindsight persistence Blocked |
| Outcome vocabulary consistent | Already implemented | `recallops/outcomes.py`, config, UI labels |

### Guardrails
No automatic production changes/restarts/deployments/DB modifications/
destructive commands: **Already implemented**. Leads with why-relevant +
missing evidence: **Already implemented**. Humans approve/confirm:
**Already implemented**. Audit who/when: **Already implemented** in SQLite. No raw secrets/keys/passwords/
unnecessary personal data in prompts/logs/screenshots/recordings:
**Already implemented** for prompts/logs/docs (redaction, payload-free logs,
evidence redaction rules); screenshots/recordings do not exist yet.
Hindsight down = unavailable, never fabricated memories: **Already
implemented**.

## Section 6 — Demo, jury narrative, evidence
| Item | Status | Evidence |
|---|---|---|
| 5-7 minute sequence | Already implemented (script) | `docs/demo-scripts.md` PDF sequence + synthetic fixture |
| On screen: real Retain reference+timestamp | Blocked | Panel ready; no live key |
| Recall relevance + source references | Partially implemented | UI ready, mock shown locally |
| Outcome label per recalled experience | Already implemented | UI + tests |
| Reflect from multiple memories, traceable | Partially implemented | Local/fake only |
| Persistence check | Partially implemented / Blocked | SQLite restart tested and labelled; Hindsight fresh-process check Blocked on app key |
| Jury questions prepared | Already implemented | `docs/judge-qa.md` PDF section, incl. precise unverified vector-DB answer and limitations |
| Evidence package | Partially implemented | `evidence/` templates/checklist only, clearly empty; no fake evidence |

## Section 7 — GitHub, deployment, submission
| Item | Status | Evidence |
|---|---|---|
| README overview/diagram/prereqs/env/setup/run/tests/demo | Already implemented | `README.md` (Mermaid) |
| Hindsight section: choice/approach/flow/limitations | Already implemented | `README.md`, `docs/hindsight-use.md` |
| `.env.example` placeholders only | Already implemented | Checked; no real values |
| Remove debug credentials/local paths/temporary data/unused files | Partially implemented | Shared account + doc credential lines removed; doc grep clean (see handoff). Packaging must still exclude caches/venv/pytest cache |
| Synthetic fixtures + repeatable two-incident tests | Already implemented | `fixtures/two_incident_demo.json`, lifecycle test |
| Clear commits/branches, reviewed diffs | Missing / Blocked | Not a git repo; team decision |
| Deployment settings, origins, secrets, connectivity | Partially implemented | `docs/deployment.md`: local first, optional persistent-disk host untested, ephemeral-filesystem warning; nothing deployed |
| Clean-browser loop verification | Blocked | No browser pass yet; no deployment |
| Fallback recording/screenshots, distinguished from live | Missing | Plan in `evidence/README.md` + demo docs; no recording yet |
| Truthful service health / Hindsight status | Already implemented | Configured vs verified; mock NOT Hindsight |
| GitHub repository deliverable | Blocked | Team decision |
| Demo video Retain → Recall → Reflect | Missing | Storyboard ready; record after live checks |
| Live demo + fallback | Partially implemented | Local demo ready, mock memory labelled; real Hindsight demo Blocked on app key |
| Article/report | Partially implemented | `docs/article-draft.md`; publish only with true mode/numbers |
| Evidence folder | Partially implemented | Templates only, empty by design |

Section 8 priority order P0-P5 was followed in substance: audit first (P0),
Hindsight code/fake verification with live gate named Blocked (P1),
backend-frontend workflow (P2), paraphrase/outcome/persistence/failure tests
(P3, local/fake), Memory Centre evidence surfaces (P4), docs/demo/submission
polish (P5). Live P1 remains the highest-value next step.

## Section 9 — Final acceptance checklist (honest, per item)
| Item | Status |
|---|---|
| Audit identifies built vs remaining; no unnecessary rebuilds | Already implemented — this file + `docs/INVENTORY.md` |
| New incident submitted/analysed/investigated/updated through real backend APIs | Already implemented locally — real FastAPI + persistent SQLite; live Hindsight memory Blocked |
| Hindsight Retain stores useful privacy-screened experience | Blocked — coded/fake-tested; no live key |
| Hindsight Recall retrieves relevant memory for differently worded incident | Blocked — mock/fake only |
| Hindsight Reflect traceable pattern summary across memories | Blocked — local counts/fake only |
| Failed, attempted, verified, inconclusive distinct | Already implemented |
| Memory persists across sessions/restarts as intended | Partially implemented / Blocked — SQLite structured records persist (tested); real Hindsight memory persistence untested, no app key |
| Unavailable Hindsight honest degraded, never mock success | Already implemented (coded/fake-tested) |
| UI source references, verification state, service status accurate | Already implemented (DOM-stub; browser visual pass Blocked) |
| Clean end-to-end test/demo repeatable from docs | Partially implemented — local SQLite + mock memory yes; real-Hindsight repeat Blocked |
| README, demo video, live demo, evidence package ready | Partially implemented — README/docs/templates ready; video, real live demo and real evidence Missing/Blocked |

## Next exact steps
See `START_HERE.md`, in order: app Hindsight key in `.env`, then
`scripts/verify_hindsight.py` + fresh-process persistence, seed and
threshold tuning; Band AI genuine use/note; browser QA; GitHub for code
submission; rehearsals, video, per-member content, organiser answers,
submission; fill `evidence/` with real redacted artefacts only. Groq
optional; hosting optional and persistent-disk only (`docs/deployment.md`).
