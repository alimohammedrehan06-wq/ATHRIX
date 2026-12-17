# Submission checklist

> PROJECT-K — AI-Powered Self-Learning Incident Intelligence Agent. Team: Dasari Sumith (Team Leader), Mohammad Rehan Ali, G. Sree Satvik Reddy. Codename/package: RecallOps/`recallops`. Pages: login/signup, overview, new incident, incident detail, Memory Centre/item, history, analytics, tools, settings, help. Optional Groq LLM layer disabled by default (deterministic local structuring is the core; validated LLM leads only if explicitly enabled, never facts); persistent local SQLite for structured records (no account needed locally); no live Hindsight/Groq call from the app yet; `MEMORY_MODE=mock` is bannered TF-IDF (NOT Hindsight), simulated is labelled, configured ≠ verified. Outcomes: Suggested → Attempted → engineer-confirmed Verified successful/Failed/Inconclusive. See `../HANDOFF_REPORT.md`.

Known from the official doc: Hindsight mandatory (Cloud or OSS), Band AI desktop listed required, GitHub + demo video + live demo + Hindsight-use explanation, article + social + video per member, coding agents allowed. **Not in the doc we have: deadline, team rules, submission portal, content-guide link.** Never invent these — get them from organisers and write them here with source and date.

- Deadline: [CONFIRMED VALUE / SOURCE / DATE]
- Portal: [CONFIRMED LINK / SOURCE]
- Team rules: [CONFIRMED]
- Content guide: [CONFIRMED LINK]
- Demo/video time limits: [CONFIRMED]

## Technical

- [ ] This repo (`project-k-formal`, see `../START_HERE.md`) is the one submitted/demoed, locally first; bannered mock-memory mode kept only as the labelled offline fallback
- [ ] Local SQLite proven: fresh signup, records still there after an app restart, tenant isolation spot-checked (second org empty, cross-org id 404, unauthenticated calls rejected), `project-k.db` backed up with the app stopped and never committed
- [ ] Local click-through in real Hindsight mode passed; hosting only if needed, only on a persistent-disk host, and re-checked end to end (`deployment.md`) — no live URL claimed before that
- [ ] Hindsight called server-side only; Memory Off labelled generic runbook (optional LLM disabled by default; not this baseline)
- [ ] Demo rehearsed at talking pace (three rehearsals); slow/unavailable Hindsight fallback practised and handled calmly
- [ ] Real Hindsight tested live; bank ID, seed count, smoke-test results recorded in `hindsight-use.md`
- [ ] Mock bannered, never demoed/recorded as Hindsight; no silent mock fallback
- [ ] Novel incident honest in real mode; thresholds tuned and recorded
- [ ] Citations shown and verified; guardrails, redaction, malicious-log test passing
- [ ] Timeouts/retries/friendly errors; latency measured; loading states honest
- [ ] Tests pass from a fresh clone; README commands verified by a teammate who did not write them
- [ ] Benchmark response saved from the app (Tools page (deploy risk & benchmark) / GET /api/benchmark JSON, with date + mode); `benchmark-report.md` matches it exactly
- [ ] No secrets in repo, history, screenshots, or video; `.env` git-ignored; rotate if needed
- [ ] Repo clean: no `project-k.db`/database backups, `.venv`, caches or dead experiments on main; meaningful commits; `START_HERE.md` checklist state accurate

## Submission items

- [ ] GitHub public (or as rules require), README judge-ready, placeholders filled
- [ ] Demo video uploaded, captioned, simulated label visible, link checked privately
- [ ] Live demo ready: local laptop demo (primary), or [LIVE URL, only once a persistent-disk deployment exists and was re-checked] if the confirmed format requires one; bannered mock-memory fallback + backup video ready either way
- [ ] Hindsight-use explanation (`hindsight-use.md`) true to final code
- [ ] Article + social + video for **every** member (`content-checklist.md` complete)
- [ ] Band AI note genuine and complete
- [ ] Slides only if required; exported file proofread if used
- [ ] Team names/roles/accounts correct everywhere

## Final hour

- [ ] Code frozen; only demo-breaking fixes, each with a test and a rehearsal
- [ ] Fresh demo bank seeded/verified; backup video local; second laptop ready
- [ ] Submit with time to spare; screenshot the confirmation; re-check every link in a private window
- [ ] No first-place, production, market, or unmeasured claims anywhere

Update 2026-12-16:
- [ ] `../PDF_COMPLIANCE_AUDIT.md` re-checked; every Blocked item either
      genuinely closed with real evidence or stated honestly
- [ ] `../evidence/` filled only with real, secret-redacted Hindsight
      screenshots/logs/references/traceability (templates are empty now)
- [ ] Local suite re-run from a fresh unzip and recorded exactly; browser screenshot/keyboard/screen-reader pass done
- [ ] No shared credential, local machine path, temporary data or stale
      test/LLM claim in docs or code
