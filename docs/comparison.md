# Local SQLite now vs a production database later

> PROJECT-K — AI-Powered Self-Learning Incident Intelligence Agent. Team: Dasari Sumith (Team Leader), Mohammad Rehan Ali, G. Sree Satvik Reddy. Codename/package: RecallOps/`recallops`. Persistent local SQLite for structured records (no account needed locally); no live Hindsight/Groq call from the app yet; `MEMORY_MODE=mock` is bannered TF-IDF (NOT Hindsight), simulated is labelled, configured ≠ verified. See `../HANDOFF_REPORT.md`.

Plain comparison. The right column is **future work, not implemented**:
there is no Postgres or `DATABASE_URL` support in this repo.

| | This version (FastAPI + local SQLite) | A production version (later) |
|---|---|---|
| Data + auth | One SQLite file (`PROJECT_K_DB_PATH`, default `project-k.db`); pbkdf2 passwords, hashed session tokens, organisation-scoped queries | Managed database, migrations, roles/invites, password reset |
| Hosting | Local laptop first; optionally one instance on a persistent-disk host (untested, `deployment.md`) | Multiple instances, backups, monitoring, TLS |
| Cost to start | $0 and zero accounts locally | A server + managed database, or free tiers with their own caps |
| The catch | One file, one instance, demo-scale concurrency; you must back the file up yourself | Your ops time: backups, upgrades, monitoring |
| Lock-in | None: everything, schema included, is in git | Depends on the provider |
| Testability | Full local test suite, database included, no network | Same, plus migration/load testing |
| Features | Core demo: orgs, incidents, outcomes, timeline, audit fields | Also invites/roles, password reset, webhooks, notifications, retention, admin |

**Missing in this version, honestly:** team invites/roles beyond owner,
password reset, billing, webhooks/integrations, notifications, retention
jobs, httpOnly-cookie sessions, a same-LLM ablation, multi-instance
scaling, and production operations (automated backups, monitoring).

**Recommendation.** Hackathon: this version. It runs on a laptop with no
account, the structured records genuinely persist across restarts, and
the only live service the demo needs is Hindsight — which is the point
of the hackathon. Market: move the structured store to a managed
database behind the same store interface, add the product features
above, and keep Hindsight as the experience-memory layer. Do not claim
that version exists today.
