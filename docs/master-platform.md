# ATHRIX Master Platform — Autonomous Engineering Intelligence

ATHRIX is one unified system, not disconnected features:

**DETECT → REMEMBER → INVESTIGATE → PREDICT → SIMULATE → PREPARE →
APPROVE → RECOVER → VERIFY → LEARN**

Hindsight (Retain / Recall / Reflect) remains the permanent
experience-memory foundation. Confirmed facts, current telemetry,
hypotheses, predictions and simulated data are labelled distinctly
everywhere; an unverified prediction is never retained as fact.

## Modules

| Module | What it does | API |
|---|---|---|
| Hindsight | Retain verified outcomes, Recall past incidents/fixes, Reflect across memories with evidence | `/api/memory/recall`, `/api/memory/reflect`, outcome + postmortem learning |
| SENTINEL | Security guardian: auth failures, suspicious logins, session/API patterns, credential-exposure flags, config changes; severity alerts + timeline; suspicious ≠ confirmed breach | `GET/POST /api/sentinel`, `POST /api/sentinel/events/{id}/ack` |
| SHIELD | Backend-only secrets, scanning/redaction, hashed scoped API keys, SSRF/prompt-injection defence, RBAC, audit | `GET /api/shield/status`, `/api/api-keys`, `/api/audit` |
| SELF-HEAL | Measured health states, circuit breaker, bounded retry outbox, allowlisted reversible recovery | `GET /api/selfheal/status`, `POST /api/selfheal/recover` |
| FUTUREGUARD | WHAT COULD BREAK NEXT? Evidence-based risk, prep checklist, ack → confirmed/disproved lifecycle, precision on decided predictions | `GET /api/futureguard`, `/ack`, `/outcome`, `/metrics` |
| DIGITAL TWIN | Virtual infrastructure model; isolated failure simulation with cascade, history, recovery strategies + risks, before/after | `GET /api/digital-twin`, `POST /api/digital-twin/simulate` |
| CHAOS PREDICTOR | Failure scenarios from history/dependencies/failed fixes; suggests Twin simulations; never runs production chaos | `GET /api/chaos-predictor` |
| DEPLOYMENT GUARD | Paste-diff risk assessment: migration/secret/auth/config warnings, similar-change history, checks, rollback | `GET/POST /api/deployment-guard/assess` |
| TEAM BRAIN | Decisions/handovers/lessons, ownership, handover summary, prep checklist, searchable knowledge | `GET /api/team-brain`, `POST /api/team-brain/notes` |
| ROOTCAUSE DNA | Cross-incident recurring-cause clusters, shared dependencies, supporting/contradicting evidence; correlation ≠ causation | `GET /api/rootcause-dna` |
| COST GUARD | Cost observations, trends, spike alerts, forecast with uncertainty; simulated billing labelled until a provider integration is authorised | `GET /api/cost-guard`, `POST /api/cost-guard/observations` |
| COMMANDER | Incident coordination: severity, ownership, tasks, management summary/status report | `GET /api/commander`, `POST /api/commander/tasks`, `POST /api/commander/tasks/{id}` |
| KNOWLEDGE GRAPH | SQLite-derived relationship graph: incidents, causes, services, dependencies, deployments, fixes, outcomes, predictions | `GET /api/knowledge-graph?query=` |
| QUALITY WATCH | Recorded quality/regression checks, repeated-failure alerts, fixed-bug recurrence linked to previous resolution | `GET /api/quality-watch`, `POST /api/quality-watch/checks` |
| AUTOPILOT | Orchestrates all modules in the DETECT→LEARN cycle with permission levels Observe/Recommend/Simulate/Approved execution/Emergency; human approval gate; every step has evidence, verification and rollback text | `GET/POST /api/autopilot/runs`, `/approve`, `/steps/complete` |

## Safety model

- No unrestricted autonomous execution. Self-Heal/Autopilot execute
  only allowlisted, reversible actions; high-impact operations require
  human approval (owner/admin). Emergency level is predefined,
  tested, authorised policies only.
- Digital Twin and Chaos Predictor are isolated simulations; they
  cannot modify production systems.
- Deployment Guard starts with manual diff/paste. Git/CI, cloud
  monitoring and billing integrations need authorised credentials;
  adapters are labelled demonstration mode until connected — no
  connection is claimed.
- Cost savings and forecasts are estimates with uncertainty until
  measured. FutureGuard risk is evidence levels, not probabilities.
- Mock memory is bannered and is not Hindsight. Live Hindsight needs
  the app's own key in the environment (see `docs/setup-keys.md`).

## Data model (schema v6, 36 tables)

New tables: `security_events`, `predictions`, `twin_scenarios`,
`deployment_assessments`, `quality_checks`, `cost_observations`,
`team_tasks`, `team_notes`, `graph_edges`, `autopilot_runs`,
`autopilot_steps`. All organisation-scoped; migrations are additive
and preserve existing records.
