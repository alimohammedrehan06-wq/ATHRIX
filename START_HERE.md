# START HERE — ATHRIX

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
> laptop (see below); genuine Band AI use, demo video and submission
> remain pending.
## Advanced build update

Incident command (SLA/assignment/escalation/workflow), post-mortem
generator + publish→retain learning loop, runbook effectiveness
tracking (worked / failed / temporary, with incident evidence),
recurrence risk, blast radius/dependencies, similar-incident graph,
what-changed, API-key webhook ingestion with deduplication, log
redaction preview, notifications, saved views/search, exports,
audit viewer, session management, organisation MFA-required +
retention/purge, memory outbox retry when Hindsight is down, and
`GET /api/ready`. Schema **v8, 49 tables** (`docs/database.md`);
contract in `docs/advanced-features.md` and `docs/API_CONTRACT.md`;
security in `SECURITY.md`; backup/restore drill in
`docs/deployment.md` (`scripts/backup_db.py` +
`scripts/verify_backup.py`). Phrase-by-phrase compliance table
(remembers past incidents; root causes; resolution steps; which
runbooks worked and failed/temporary; learns from post-mortems;
suggests faster fixes for similar issues; production-down
speed/value — every minute counts): `PDF_COMPLIANCE_AUDIT.md`.
Test count: see `IMPLEMENTATION_REPORT.md` for the final count; older counts below are historical. Pattern ML
unchanged: advisory, 98.19% synthetic held-out, 32 categories,
caveated. Mock memory remains bannered TF-IDF, NOT Hindsight;
simulated data labelled; human-in-the-loop, nothing auto-executes.


AI-Powered Self-Learning Incident Intelligence Agent. Team: Dasari Sumith
(Team Leader), Mohammad Rehan Ali, G. Sree Satvik Reddy. Codename RecallOps;
Python package `recallops`. This `athrix-formal` repo is the complete
current version: all SPA pages (login/signup, overview, new incident,
incident detail, Memory Centre/item, history, analytics, tools, settings,
help), backend, tests and submission docs. Read `HANDOFF_REPORT.md` next. Version identity: user-facing desktop
release **ATHRIX 2.0 (2.0.0)**; internal API `VERSION`
`2.0.0`; pattern-ML model `pattern-ml-2.0.0` —
distinct identifiers, not interchangeable. There is **no verified
`Setup.exe` and no GitHub Releases download**; run from the zip/repo
(`run.bat`/`run.sh`) and do not promise an installer. Final-build
Hindsight live proof: `docs/hindsight-live-proof.md` (BLOCKED in the
build workspace — no app key there — pending on Rehan's laptop).

**Stack truth:** FastAPI + static UI, **persistent local SQLite** for
structured records (`ATHRIX_DB_PATH`, default `athrix.db` in the
repo root; no account needed to run locally), Hindsight server-side only
as the intended experience-memory core. An earlier Xano design was
dropped — Xano is not mandatory in the hackathon PDF, and SQLite keeps
this simple. **Live Hindsight verification was reported PASSED
2026-12-17 on Rehan's laptop** (throwaway bank
`recallops-verify-test-edc006b7`, both synthetic Retains
`is_hindsight=True`, Recall verified rank 1 / 0.85 and failed rank 3 /
0.5412, Reflect cited records in 8.43s, fresh-process read-only
persistence passed, `run.bat` with no mock banner, status "Hindsight
(configured)", fresh org honestly no relevant history; not run in this
workspace — `evidence/hindsight-live-2026-12-17.md`). Without the app's
key configured it can still run locally with bannered mock TF-IDF
memory (`MEMORY_MODE=mock`, NOT Hindsight); SQLite records persist
across restarts (structured records only). Optional Groq LLM layer (`recallops/llm.py`) disabled by
default and not live-tested; Memory Off is a labelled generic runbook;
the core summary is deterministic local structuring. Simulated data is
labelled; configured ≠ verified. Outcomes: Suggested → Attempted →
engineer-confirmed Verified successful/Failed/Inconclusive;
suggested/attempted are never retained.

**Verified locally:** test suite (see `IMPLEMENTATION_REPORT.md` for the final count), including SQLite restart persistence, tenant
isolation and idempotency; clean-org demo and full lifecycle in
mock-labelled memory mode. See `PDF_COMPLIANCE_AUDIT.md`. NOT
screenshot-verified (no browser); do a real desktop/tablet/mobile and
keyboard pass before demo day. Earlier RecallOps/ATHRIX zips are
superseded — do not submit them as this version.

## Run it

```bash
unzip athrix-formal.zip
cd athrix-formal
./run.sh        # http://127.0.0.1:8000   (Windows: run.bat)
```

Sign up a fresh organisation (optional 78 simulated seed stories); there
is no shared account. Data persists in `athrix.db`. Backup: `python scripts/backup_db.py` (verified online backup; restore drill in `docs/deployment.md`). Safe reset: stop the app first, then delete or
move `athrix.db` and start again for a fresh empty database. Never
commit `athrix.db` or `.env`. Details: `docs/deployment.md`.

## Ordered checklist: now → submission

Dependency order. Owner is Rehan/team unless marked already done. Do not
skip ahead: each step unblocks the next.

### Already done (in this repo)

- [x] All pages, agent/backend, persistent local SQLite (schema v8, 49 tables; pbkdf2 passwords, hashed session tokens, tenant isolation, idempotency, five outcome states), seed data (78 simulated stories, labelled), 26-case caveated benchmark, pattern ML (98.19% synthetic held-out, caveated), local test suite (see `IMPLEMENTATION_REPORT.md` for the final count), HANDOFF_REPORT.md, PDF_COMPLIANCE_AUDIT.md, evidence record `evidence/hindsight-live-2026-12-17.md`
- [x] Hindsight Retain/Recall/Reflect server-side adapter + `scripts/verify_hindsight.py`; live verification reported PASSED 2026-12-17 on Rehan's laptop (see above; re-run on final build/demo bank before recording), bannered mock TF-IDF fallback, optional Groq disabled by default
- [x] Architecture, API contract, local-first run/hosting guide (`docs/deployment.md`), stack comparison (`docs/comparison.md`)
- [x] All submission docs adapted to SQLite + Hindsight
      (`docs/demo-scripts.md`, `pitch-and-slides.md`, `judge-qa.md`,
      `demo-video-storyboard.md`, `article-draft.md`, `social-posts.md`,
      `content-checklist.md`, `submission-checklist.md`,
      `organiser-questions.md`, `demo-day-plan.md`, `benchmark-report.md`,
      `hindsight-use.md`, `band-ai-note.md`, `setup-keys.md`)

### Rehan / team, in order

1. **Re-verify on the final build/demo bank + seed/thresholds.** Live
   verification already reported PASSED 2026-12-17 on Rehan's laptop
   (`evidence/hindsight-live-2026-12-17.md`); do not rely on that alone
   for the recording. Check hackathon credits/rules with the organisers
   (message below; full list in `docs/organiser-questions.md`). Keep the
   app's key in a password manager and the app's `.env` only — never
   chat, slides or git (`docs/setup-keys.md`). **Re-run the exact live
   check on the final build** (`scripts/verify_hindsight.py`; key in env
   only, synthetic data, throwaway bank):

   ```bash
   HINDSIGHT_BASE_URL=https://api.hindsight.ai HINDSIGHT_API_KEY=<from password manager> \
       python -m scripts.verify_hindsight --i-understand-this-writes-to-hindsight
   # then, in a FRESH process/terminal with the same env, run the exact
   # --check-persistence --bank-id <printed bank id> command it prints
   ```

   It refuses without the explicit write flag + key + base URL, retains a
   synthetic verified and a failed experience, recalls a differently
   worded query, reflects, and prints references/timestamps; the fresh
   process only recalls/reflects. Save real, secret-redacted output in
   `evidence/` alongside the 2026-12-17 record. If it fails, record the
   failure — do not tune it into a pass, and do not present mock as
   Hindsight. Then, locally with
   `MEMORY_MODE=hindsight` in `.env`: sign up the demo organisation, seed
   Hindsight from the laptop (`python -m scripts.seed --hindsight`;
   never live on stage; takes minutes + credits), tune evidence thresholds so the novel incident still says
   "no relevant history", click the whole demo, and re-run the benchmark
   — save the response and update `docs/benchmark-report.md` with
   measured real-mode numbers only. Optional Groq stays disabled unless
   the team deliberately sets `LLM_MODE=groq` + the app's own working
   server-side key (Muse-side Groq checks got 403 three times, no
   generation; `docs/setup-keys.md`); it is not required.
2. **Band AI genuine use/note.** Use Band AI desktop for real team work as
   the organisers require, and fill in `docs/band-ai-note.md` truthfully
   with who/when/what. Do not invent an integration or claim runtime use
   that did not happen.
3. **Browser QA.** Real desktop/tablet/mobile, keyboard-only and
   screen-reader pass on the local app; fix what it finds. This has never
   been screenshot-verified.
4. **GitHub.** Push **this** repo for code submission only when the team
   decides (check `.env` and `*.db` are gitignored and no secret or
   database file is in history). Public or private per the organisers'
   answer. Fill README placeholders as they become true. Hosting is
   optional and untested: local laptop is the primary demo; a hosted
   demo needs a persistent disk for SQLite (`docs/deployment.md`).
5. **Rehearse.** Minimum three rehearsals (`docs/demo-day-plan.md`):
   flow, hostile Q&A (`docs/judge-qa.md`), broken-network fallback.
   Back up `athrix.db` (app stopped) before demo day, keep a second
   laptop with this repo, and make sure every member can explain
   retain/recall/reflect, the guardrails, and what is simulated/mock.
6. **Record the demo video.** Follow `docs/demo-video-storyboard.md` in
   real Hindsight mode on the local app, captions on, simulated label
   visible. Upload, check the link in a private window, keep a local
   copy as the demo-day backup.
7. **Per-member article / social / video.** Each member completes
   `docs/content-checklist.md` from `docs/article-draft.md` and
   `docs/social-posts.md`, adapted to the official content guide once
   the organisers answer. Real-mode screenshots only, no invented
   numbers or handles.
8. **Organiser answers + submit.** Paste the organisers' answers, with
   source and date, into `docs/organiser-questions.md` and
   `docs/submission-checklist.md` (deadline, portal, content guide,
   Band AI, demo format — chase them early, everything depends on
   them). Then work `docs/submission-checklist.md` top to bottom, freeze
   code, re-check every link in a private window, submit with time to
   spare, and screenshot the confirmation.

## Copy-paste message to the team head / organisers

Fill the brackets, send as-is:

```text
Hello, we're ATHRIX, building ATHRIX for the Engineering & DevOps
Incident Response Agent idea at HackwithHyderabad 4.0. Could you please
confirm a few things we could not find in the doc we have?

1. What is the submission deadline (date, time, timezone), and what is
   the submission portal/form link?
2. Could you share the content-guide link, and the exact per-member
   deliverables (article, social post, video — platforms, length,
   hashtags/handles)?
3. What must Band AI desktop be used for, and how is compliance checked?
4. What are the team-size and eligibility rules?
5. Are the 15 suggested ideas mandatory choices, or examples we can
   build beyond? (ATHRIX fits the Incident Response Agent idea
   either way.)

Thank you — [NAME], ATHRIX, [CONTACT]
```

Longer version (demo format, Hindsight credits, repo rules, live-URL
requirement): `docs/organiser-questions.md`.

## Where everything lives

- Run/test/host: `README.md`, `docs/deployment.md`, `docs/setup-keys.md`
- Why this shape: `docs/architecture.md`, `docs/comparison.md`, `docs/API_CONTRACT.md`
- Present: `docs/demo-scripts.md`, `docs/pitch-and-slides.md`, `docs/judge-qa.md`, `docs/demo-day-plan.md`
- Record/publish: `docs/demo-video-storyboard.md`, `docs/article-draft.md`, `docs/social-posts.md`, `docs/content-checklist.md`
- Prove/submit: `docs/hindsight-use.md`, `docs/benchmark-report.md`, `docs/band-ai-note.md`, `docs/submission-checklist.md`, `docs/organiser-questions.md`
