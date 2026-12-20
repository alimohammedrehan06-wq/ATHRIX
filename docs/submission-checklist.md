# Submission checklist

> ATHRIX — AI-Powered Self-Learning Incident Intelligence Agent. Team: Dasari Sumith (Team Leader), Mohammad Rehan Ali, G. Sree Satvik Reddy. Codename/package: RecallOps/`recallops`. Pages: login/signup, overview, new incident, incident detail, Memory Centre/item, history, analytics, tools, settings, help. Optional Groq LLM layer disabled by default (deterministic local structuring is the core; validated LLM leads only if explicitly enabled, never facts); persistent local SQLite for structured records (no account needed locally); live Hindsight verification reported PASSED 2026-12-17 on Rehan's laptop (see `../evidence/hindsight-live-2026-12-17.md`; not run in this workspace; no live Groq verification claimed); `MEMORY_MODE=mock` is bannered TF-IDF (NOT Hindsight), simulated is labelled, configured ≠ verified. Outcomes: Suggested → Attempted → engineer-confirmed Verified successful/Failed/Inconclusive. See `../HANDOFF_REPORT.md`.

Known from the official doc: Hindsight mandatory (Cloud or OSS), Band AI desktop listed required, GitHub + demo video + live demo + Hindsight-use explanation, article + social + video per member, coding agents allowed. **Not in the doc we have: deadline, team rules, submission portal, content-guide link.** Never invent these — send `organiser-questions.md` and write answers here with source and date.

Status 2026-12-17: live Hindsight verification reported PASSED on
Rehan's laptop (synthetic data, throwaway bank
`recallops-verify-test-edc006b7`, both Retains `is_hindsight=True`,
Recall verified rank 1 score 0.85 + failed rank 3 score 0.5412,
Reflect cited records in 8.43s, fresh-process read-only persistence
passed, `run.bat` no mock banner, "Hindsight (configured)", fresh org
honestly no relevant history; not run in this workspace;
`../evidence/hindsight-live-2026-12-17.md`). Formal classic UI, local
SQLite schema v8 (49 tables), guided symptom intake, pattern ML 98.19%
synthetic held-out (caveated, advisory), final test count (see `../IMPLEMENTATION_REPORT.md` for the final count), simulated seed labelled.

- Deadline: [CONFIRMED VALUE / SOURCE / DATE]
- Portal: [CONFIRMED LINK / SOURCE]
- Team rules: [CONFIRMED]
- Content guide: [CONFIRMED LINK]
- Demo/video time limits: [CONFIRMED]

## Technical

- [ ] This repo (`athrix-formal`, see `../START_HERE.md`) is the one submitted/demoed, locally first; bannered mock-memory mode kept only as the labelled offline fallback
- [ ] Local SQLite proven: fresh signup, records still there after an app restart, tenant isolation spot-checked (second org empty, cross-org id 404, unauthenticated calls rejected), `athrix.db` backed up with the app stopped and never committed
- [ ] Local click-through in real Hindsight mode re-checked on the final build/demo bank (2026-12-17 laptop verification is recorded, but recording/submission must match the final build); guided symptom intake shown; hosting only if needed, only on a persistent-disk host, and re-checked end to end (`deployment.md`) — no live URL claimed before that
- [ ] Hindsight called server-side only; Memory Off labelled generic runbook (optional LLM disabled by default; not this baseline)
- [ ] Demo rehearsed at talking pace (three rehearsals); slow/unavailable Hindsight fallback practised and handled calmly
- [x] Real Hindsight verification reported live 2026-12-17 (bank `recallops-verify-test-edc006b7`, scores/timing in `../evidence/hindsight-live-2026-12-17.md` and `hindsight-use.md`)
- [ ] Demo-bank seed count + final-build smoke-test results recorded in `hindsight-use.md` / `../evidence/` with redacted primary screenshots/logs
- [ ] Mock bannered, never demoed/recorded as Hindsight; no silent mock fallback
- [x] Fresh-org incident honestly showed no relevant history in the reported 2026-12-17 real-mode run
- [ ] Novel incident re-checked on demo bank; thresholds tuned and recorded
- [ ] Citations shown and verified; guardrails, redaction, malicious-log test passing
- [ ] Timeouts/retries/friendly errors; latency measured; loading states honest
- [ ] Tests pass from a fresh clone with final count recorded (see `../IMPLEMENTATION_REPORT.md` for the final count); README commands verified by a teammate who did not write them
- [ ] Benchmark response saved from the app (Tools page (deploy risk & benchmark) / GET /api/benchmark JSON, with date + mode); `benchmark-report.md` matches it exactly
- [ ] No secrets in repo, history, screenshots, or video; `.env` git-ignored; rotate if needed
- [ ] Repo clean: no `athrix.db`/database backups, `.venv`, caches or dead experiments on main; meaningful commits; `START_HERE.md` checklist state accurate

## Submission items

- [ ] GitHub public (or as rules require), README judge-ready, placeholders filled
- [ ] Demo video recorded from `demo-scripts.md` RECORD NOW script (about 3:35), uploaded, captioned, simulated label visible, no mock banner/keys, link checked privately; 50-second social cut recorded
- [ ] Live demo ready: local laptop demo (primary), or [LIVE URL, only once a persistent-disk deployment exists and was re-checked] if the confirmed format requires one; bannered mock-memory fallback + backup video ready either way
- [ ] Hindsight-use explanation (`hindsight-use.md`) true to final code
- [ ] Article + social + video for **every** member — Dasari Sumith, Mohammad Rehan Ali, G. Sree Satvik Reddy (`content-checklist.md` complete, links checked privately)
- [ ] Band AI note genuine and complete
- [ ] Slides only if required; exported file proofread if used
- [ ] Team names/roles/accounts correct everywhere

## Final hour

- [ ] Code frozen; only demo-breaking fixes, each with a test and a rehearsal
- [ ] Fresh demo bank seeded/verified; backup video local; second laptop ready
- [ ] Submit with time to spare; screenshot the confirmation; re-check every link in a private window
- [ ] No first-place, production, market, or unmeasured claims anywhere

Update 2026-12-17:
- [ ] `../PDF_COMPLIANCE_AUDIT.md` re-checked; every remaining Blocked
      item either genuinely closed with real evidence or stated honestly
      (live Hindsight verification itself is reported passed — see above)
- [x] `../evidence/hindsight-live-2026-12-17.md` filed (redacted reported record, no secrets)
- [ ] `../evidence/` primary redacted screenshots/logs from the final
      build/demo bank attached; no mock/simulated-provider material
      labelled as real
- [ ] Local suite re-run from a fresh unzip and final count recorded exactly (see `../IMPLEMENTATION_REPORT.md` for the final count); browser screenshot/keyboard/screen-reader pass done
- [ ] Organiser message sent (`organiser-questions.md`) and answers logged with source/date; deadline/portal/content guide/Band AI filled from answers only
- [ ] No shared credential, local machine path, temporary data or stale
      test/LLM claim in docs or code
