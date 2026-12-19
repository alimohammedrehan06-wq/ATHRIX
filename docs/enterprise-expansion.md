# ATHRIX Enterprise Expansion

Philosophy: **REMEMBER, UNDERSTAND WHY, PREDICT, PREPARE, ACT ONLY
WITH RIGHT AUTHORITY, VERIFY, LEARN.** Extension of the Master
Platform (`docs/master-platform.md`), integrated through Autopilot
and Hindsight. Schema v7, 46 tables.

| Capability | Implementation | Classification |
|---|---|---|
| TRUST | Evidence-backed decisions with supporting/contradicting stored incident citations, missing info, confidence-as-evidence-volume, verification checks, challenge/revise/outcome history | Fully implemented + tested |
| DISASTER SHIELD | Backup records, objectives, real isolated restore test (temp backup + SQLite integrity check, live DB untouched); recoverable claimed only after passed test | Fully implemented + tested (local DB; external backup providers not connected) |
| GAME DAY | Scenario generator from history incl. failed fixes to avoid, 7-criteria evaluation, session history | Fully implemented + tested (simulation) |
| BUSINESS IMPACT | Service→business-function profiles, estimated hourly impact labelled estimate, dependents, manager view | Fully implemented + tested (estimates, not measured losses) |
| DRIFT WATCH | Expected vs observed observations, drift risk with historical linkage, proposed correction; no production overwrite without approval | Fully implemented + tested (manual/authorised observations; no live infra polling) |
| GOVERNANCE | Approval policies (owner/admin enforced), roles, audit visibility, retention/export notes; no certification claimed | Fully implemented + tested |
| INTELLIGENT ROUTER | Task/sensitivity routing, restricted data stays local, bounded fallback when no LLM configured, recorded decisions with reason | Limited integration (routing real; LLM provider depends on configured key) |
| ATHRIX CONNECT | Integration registry, kinds, disconnect/revoke, honest `not_connected` status; webhook ingestion already real via `/api/ingest` | Demonstration-only for external providers until authorised credentials + real test |
| INCIDENT TIME MACHINE | Timeline replay, known-then vs learned-later, then-vs-today recommendation, lessons; history never rewritten | Fully implemented + tested |
| LEARNING SCORE | Stored-record metrics with sample sizes, null when no data, limitations stated, no unsupported attribution | Fully implemented + tested |
| SHADOW MODE | Observation-only recommendations, evaluation vs confirmed outcomes, accuracy on evaluated, production execution disabled | Fully implemented + tested |

APIs: `/api/trust`, `/api/governance`, `/api/shadow`,
`/api/disaster-shield`, `/api/game-day`, `/api/business-impact`,
`/api/drift-watch`, `/api/router`, `/api/connect`,
`/api/time-machine/{id}`, `/api/learning-score`. All authenticated,
organisation-scoped, CSRF-protected mutations.
