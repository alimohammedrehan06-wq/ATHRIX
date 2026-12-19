# Local SQLite now vs a production database later

> ATHRIX — AI-Powered Self-Learning Incident Intelligence Agent. Team: Dasari Sumith (Team Leader), Mohammad Rehan Ali, G. Sree Satvik Reddy. Codename/package: RecallOps/`recallops`. Persistent local SQLite for structured records (no account needed locally); live Hindsight verification reported PASSED 2026-12-17 on Rehan's laptop (`../evidence/hindsight-live-2026-12-17.md`); no live Groq verification claimed; `MEMORY_MODE=mock` is bannered TF-IDF (NOT Hindsight), simulated is labelled, configured ≠ verified. See `../HANDOFF_REPORT.md`.

Plain comparison. The right column is **future work, not implemented**:
there is no Postgres or `DATABASE_URL` support in this repo.

| | This version (FastAPI + local SQLite) | A production version (later) |
|---|---|---|
| Data + auth | One SQLite file (`ATHRIX_DB_PATH`, default `athrix.db`); pbkdf2 passwords, hashed session tokens, organisation-scoped queries | Managed database, migrations, roles/invites, password reset |
| Hosting | Local laptop first; optionally one instance on a persistent-disk host (untested, `deployment.md`) | Multiple instances, backups, monitoring, TLS |
| Cost to start | $0 and zero accounts locally | A server + managed database, or free tiers with their own caps |
| The catch | One file, one instance, demo-scale concurrency; you must back the file up yourself | Your ops time: backups, upgrades, monitoring |
| Lock-in | None: everything, schema included, is in git | Depends on the provider |
| Testability | Full local test suite, database included, no network | Same, plus migration/load testing |
| Features | Advanced build: incident command/SLA, post-mortems, runbook effectiveness, intelligence, webhook ingestion, notifications, saved views/search, exports, audit viewer, sessions, MFA-required/retention, outbox, readiness (`advanced-features.md`) | Also invites, password reset, billing, multi-instance admin/ops |

**Missing in this version, honestly:** team invites, password reset,
billing, email/SMS notification providers, a same-LLM ablation,
multi-instance scaling, and production operations (scheduled
backups, external monitoring/alerting on readiness). Roles/RBAC,
webhooks, in-app notifications, retention/purge, httpOnly-cookie
sessions and verified manual backups are in the advanced build.

**Recommendation.** Hackathon: this version. It runs on a laptop with no
account, the structured records genuinely persist across restarts, and
the only live service the demo needs is Hindsight — which is the point
of the hackathon. Market: move the structured store to a managed
database behind the same store interface, add the product features
above, and keep Hindsight as the experience-memory layer. Do not claim
that version exists today.
