"""Structured data store: persistent local SQLite (stdlib ``sqlite3``).

This is the ONLY structured store. No account, no network service and no
extra dependency: the database is one file on the machine running the app
(``ATHRIX_DB_PATH``, default ``athrix.db`` in the repo root), so the
primary way to run ATHRIX is simply on a laptop. Structured records
survive a backend restart. A serverless host with an ephemeral filesystem
would NOT give that file persistence, and this code claims nothing else.

SQLite holds the structured records only -- organisations, users, sessions,
incidents, incident memories (the confirmed-outcome records), notes,
actions, timeline and audit. It is NOT a substitute for Hindsight: semantic
memory (Retain / Recall / Reflect) lives in ``recallops/memory.py``, and in
mock memory mode TF-IDF merely recomputes over these stored records.

Design notes:

- Real tables and real columns, foreign keys on, indexes on organisation,
  ids, email and the session-token hash. The one JSON column is
  ``incidents.logs_json``: an ordered list of free-text log lines is
  genuinely flexible and is never queried by line.
- One short-lived connection per operation (thread-safe under FastAPI's
  threadpool), WAL journal, busy timeout, and ``BEGIN IMMEDIATE`` for
  writes so an idempotency check and its insert cannot race another writer.
  Partial unique indexes back the idempotency keys at the database level.
- Auth: PBKDF2-HMAC-SHA256 password hashes with a per-user salt; random
  session tokens of which only the SHA-256 hash is stored, with expiry.
  Tenant isolation is enforced here, server-side: every query is scoped to
  the session user's organisation, and another organisation's record is a
  404, never a 403.
- A corrupt or unavailable database is an honest 503 ``StoreError``;
  nothing is invented in its place.
"""
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import mfa as _mfa
from .outcomes import label_for, state_for_raw

MEMORY_FIELDS = ["arc", "service", "title", "symptoms", "recent_change",
                 "fix_attempted", "outcome", "recurrence", "root_cause",
                 "recommended_fix", "first_check", "severity", "occurred_at",
                 "simulated", "source",
                 # ATHRIX additions (null on seed rows, derived on read)
                 "outcome_state", "environment", "evidence",
                 "confirmed_by_name", "confirmed_by_email", "confirmed_at",
                 "source_incident_id", "client_request_id"]

INCIDENT_DEFAULTS = {"description": "", "environment": "unspecified",
                     "severity": "unspecified", "occurred_at": None,
                     "created_by_name": None, "created_by_email": None,
                     "client_request_id": None,
                     "recent_change": "", "logs": [], "status": "open",
                     "assignee_id": None, "assignee_name": None,
                     "assignee_email": None, "priority": None,
                     "workflow_stage": "new", "sla_due_at": None,
                     "acknowledged_at": None, "escalated_at": None,
                     "escalation_level": 0, "source": "manual",
                     "fingerprint": None}


def parse_iso(value):
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def fmt_iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def priority_for(severity):
    return PRIORITY_FOR_SEVERITY.get((severity or "unspecified").lower(), "P3")


def sla_due_for(created_at_text, severity):
    base = parse_iso(created_at_text) or datetime.now(timezone.utc)
    hours = SLA_HOURS.get((severity or "unspecified").lower(), 24)
    return fmt_iso(base + timedelta(hours=hours))


def sla_payload(incident, now=None):
    """SLA + acknowledgement timer (production-down speed). Computed
    from stored timestamps only; never invented."""
    now = now or datetime.now(timezone.utc)
    sev = (incident.get("severity") or "unspecified").lower()
    created = parse_iso(incident.get("created_at_text"))
    due = parse_iso(incident.get("sla_due_at")) or (
        created + timedelta(hours=SLA_HOURS.get(sev, 24)) if created else None)
    ack_target = ACK_TARGET_MINUTES.get(sev, 240)
    ack_due = created + timedelta(minutes=ack_target) if created else None
    acked = parse_iso(incident.get("acknowledged_at"))
    is_open = incident.get("status") != "resolved"
    minutes_remaining = (int((due - now).total_seconds() // 60)
                         if due else None)
    return {
        "due_at": fmt_iso(due) if due else None,
        "breached": bool(is_open and due and now > due),
        "minutes_remaining": minutes_remaining,
        "at_risk": bool(is_open and due and now <= due
                        and minutes_remaining is not None
                        and minutes_remaining <= 60),
        "age_minutes": (max(0, int((now - created).total_seconds() // 60))
                        if created else None),
        "ack_target_minutes": ack_target,
        "ack_due_at": fmt_iso(ack_due) if ack_due else None,
        "acknowledged_at": incident.get("acknowledged_at"),
        "ack_breached": bool(is_open and ack_due and not acked
                             and now > ack_due),
        "time_to_ack_minutes": (
            max(0, int((acked - created).total_seconds() // 60))
            if acked and created else None),
    }

_REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = _REPO_ROOT / "athrix.db"
# Pre-rename database file: honoured when it exists and athrix.db does not,
# so existing installs keep their data after the rename.
_LEGACY_DB_PATH = _REPO_ROOT / "project-k.db"
PBKDF2_ITERATIONS = 600_000  # OWASP guidance for PBKDF2-HMAC-SHA256
SESSION_TTL_SECONDS = 24 * 60 * 60  # 24h absolute expiry (was 7 days)
SCHEMA_VERSION = 8

# Advanced operations (schema v5): SLA / workflow defaults.
SLA_HOURS = {"critical": 1, "high": 4, "medium": 24, "low": 72,
             "unspecified": 24}
ACK_TARGET_MINUTES = {"critical": 15, "high": 60, "medium": 240,
                      "low": 1440, "unspecified": 240}
PRIORITY_FOR_SEVERITY = {"critical": "P1", "high": "P2", "medium": "P3",
                         "low": "P4", "unspecified": "P3"}
WORKFLOW_STAGES = ("new", "acknowledged", "investigating", "mitigated",
                   "escalated")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS organisations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    created_at_text TEXT NOT NULL,
    mfa_required INTEGER NOT NULL DEFAULT 0,
    retention_days INTEGER NOT NULL DEFAULT 365
);
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organisation_id INTEGER NOT NULL REFERENCES organisations(id),
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,          -- stored lower-cased
    role TEXT NOT NULL DEFAULT 'owner',
    password_salt TEXT NOT NULL,         -- hex; never the password itself
    password_hash TEXT NOT NULL,         -- PBKDF2-HMAC-SHA256, hex
    password_iterations INTEGER NOT NULL,
    created_at_text TEXT NOT NULL,
    auth_provider TEXT NOT NULL DEFAULT 'password',  -- password | sso
    sso_issuer TEXT,
    sso_subject TEXT,
    mfa_enabled INTEGER NOT NULL DEFAULT 0,
    mfa_secret_enc TEXT,             -- encrypted TOTP secret, never plaintext
    mfa_pending_secret_enc TEXT,     -- enrolment in progress, not yet active
    mfa_last_counter INTEGER NOT NULL DEFAULT -1  -- TOTP replay guard
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_users_sso_identity
    ON users(sso_issuer, sso_subject) WHERE sso_subject IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_users_org ON users(organisation_id);
CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash TEXT NOT NULL UNIQUE,     -- SHA-256 of the token, never the token
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    user_agent TEXT,
    last_seen_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
CREATE TABLE IF NOT EXISTS incidents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organisation_id INTEGER NOT NULL REFERENCES organisations(id),
    created_by INTEGER NOT NULL REFERENCES users(id),
    created_by_name TEXT,
    created_by_email TEXT,
    scenario_id TEXT,
    arc TEXT,
    service TEXT NOT NULL,
    title TEXT NOT NULL,
    symptoms TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    environment TEXT NOT NULL DEFAULT 'unspecified',
    severity TEXT NOT NULL DEFAULT 'unspecified',
    occurred_at TEXT,
    client_request_id TEXT,
    payload_hash TEXT,
    recent_change TEXT NOT NULL DEFAULT '',
    logs_json TEXT NOT NULL DEFAULT '[]',  -- ordered free-text lines; see module docstring
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'resolved')),
    created_at_text TEXT NOT NULL,
    updated_at_text TEXT,
    assignee_id INTEGER REFERENCES users(id),
    assignee_name TEXT,
    assignee_email TEXT,
    priority TEXT,
    workflow_stage TEXT NOT NULL DEFAULT 'new',
    sla_due_at TEXT,
    acknowledged_at TEXT,
    escalated_at TEXT,
    escalation_level INTEGER NOT NULL DEFAULT 0,
    source TEXT NOT NULL DEFAULT 'manual',
    fingerprint TEXT
);
CREATE INDEX IF NOT EXISTS idx_incidents_org ON incidents(organisation_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_incidents_idempotency
    ON incidents(organisation_id, client_request_id)
    WHERE client_request_id IS NOT NULL;
CREATE TABLE IF NOT EXISTS incident_memories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organisation_id INTEGER NOT NULL REFERENCES organisations(id),
    memory_key TEXT NOT NULL,            -- stable domain id, e.g. INC-1001
    arc TEXT, service TEXT, title TEXT, symptoms TEXT, recent_change TEXT,
    fix_attempted TEXT, outcome TEXT, recurrence TEXT, root_cause TEXT,
    recommended_fix TEXT, first_check TEXT, severity TEXT, occurred_at TEXT,
    simulated INTEGER NOT NULL DEFAULT 1,
    source TEXT,
    outcome_state TEXT CHECK (outcome_state IS NULL OR outcome_state IN
        ('verified_successful', 'failed', 'inconclusive')),
    environment TEXT, evidence TEXT,
    confirmed_by_name TEXT, confirmed_by_email TEXT, confirmed_at TEXT,
    source_incident_id INTEGER REFERENCES incidents(id),
    client_request_id TEXT,
    payload_hash TEXT,
    UNIQUE (organisation_id, memory_key)
);
CREATE INDEX IF NOT EXISTS idx_memories_org ON incident_memories(organisation_id);
CREATE INDEX IF NOT EXISTS idx_memories_source_incident
    ON incident_memories(source_incident_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_memories_idempotency
    ON incident_memories(organisation_id, source_incident_id, client_request_id)
    WHERE client_request_id IS NOT NULL;
CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organisation_id INTEGER NOT NULL REFERENCES organisations(id),
    incident_id INTEGER NOT NULL REFERENCES incidents(id),
    created_by INTEGER NOT NULL REFERENCES users(id),
    created_by_name TEXT,
    created_by_email TEXT,
    note TEXT NOT NULL,
    created_at_text TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_notes_org_incident ON notes(organisation_id, incident_id);
CREATE TABLE IF NOT EXISTS actions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organisation_id INTEGER NOT NULL REFERENCES organisations(id),
    incident_id INTEGER NOT NULL REFERENCES incidents(id),
    created_by INTEGER NOT NULL REFERENCES users(id),
    created_by_name TEXT,
    created_by_email TEXT,
    action_text TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('suggested', 'attempted',
        'verified_successful', 'failed', 'inconclusive')),
    source TEXT,
    dangerous INTEGER NOT NULL DEFAULT 0,
    attempted_by_name TEXT, attempted_by_email TEXT, attempted_at TEXT,
    confirmed_by_name TEXT, confirmed_by_email TEXT, confirmed_at TEXT,
    evidence TEXT NOT NULL DEFAULT '',
    memory_key TEXT,
    created_at_text TEXT NOT NULL,
    updated_at_text TEXT
);
CREATE INDEX IF NOT EXISTS idx_actions_org_incident ON actions(organisation_id, incident_id);
CREATE TABLE IF NOT EXISTS timeline (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organisation_id INTEGER NOT NULL REFERENCES organisations(id),
    user_id INTEGER REFERENCES users(id),
    actor_name TEXT,
    actor_email TEXT,
    kind TEXT NOT NULL,
    incident_id INTEGER REFERENCES incidents(id),
    title TEXT NOT NULL,
    detail TEXT,
    event_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_timeline_org ON timeline(organisation_id, id);
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organisation_id INTEGER NOT NULL REFERENCES organisations(id),
    user_id INTEGER REFERENCES users(id),
    actor_name TEXT,
    actor_email TEXT,
    action TEXT NOT NULL,
    detail TEXT,
    event_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_org ON audit(organisation_id, id);
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    applied_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ml_models (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    model_key TEXT NOT NULL,  -- one row per retrain; latest wins
    version TEXT NOT NULL,
    algorithm TEXT NOT NULL,
    trained_at TEXT NOT NULL,
    training_examples INTEGER NOT NULL CHECK (training_examples >= 0),
    vocabulary_size INTEGER NOT NULL CHECK (vocabulary_size >= 0),
    categories_json TEXT NOT NULL DEFAULT '[]',
    metrics_json TEXT NOT NULL DEFAULT '{}',
    artifact_json TEXT NOT NULL,
    data_note TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS ml_evaluations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    model_id INTEGER NOT NULL REFERENCES ml_models(id),
    evaluated_at TEXT NOT NULL,
    evaluation_examples INTEGER NOT NULL CHECK (evaluation_examples >= 0),
    accuracy REAL CHECK (accuracy IS NULL OR (accuracy >= 0 AND accuracy <= 1)),
    top3_accuracy REAL CHECK (top3_accuracy IS NULL OR (top3_accuracy >= 0 AND top3_accuracy <= 1)),
    ood_rejection_rate REAL CHECK (ood_rejection_rate IS NULL OR (ood_rejection_rate >= 0 AND ood_rejection_rate <= 1)),
    max_train_eval_similarity REAL,
    max_train_seed_similarity REAL,
    metrics_json TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_ml_eval_model ON ml_evaluations(model_id, id DESC);
CREATE TABLE IF NOT EXISTS ml_predictions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organisation_id INTEGER NOT NULL REFERENCES organisations(id),
    incident_id INTEGER REFERENCES incidents(id),
    model_id INTEGER REFERENCES ml_models(id),
    predicted_pattern TEXT,
    confidence REAL CHECK (confidence IS NULL OR (confidence >= 0 AND confidence <= 1)),
    ood INTEGER NOT NULL DEFAULT 0 CHECK (ood IN (0,1)),
    temporary_fix_risk TEXT,
    top3_json TEXT NOT NULL DEFAULT '[]',
    supporting_signals_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ml_pred_org_incident
    ON ml_predictions(organisation_id, incident_id, id DESC);
CREATE TABLE IF NOT EXISTS mfa_recovery_codes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    code_hash TEXT NOT NULL,         -- SHA-256 only; shown once at enrolment
    used_at TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_mfa_recovery_user
    ON mfa_recovery_codes(user_id);
CREATE TABLE IF NOT EXISTS mfa_challenges (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash TEXT NOT NULL UNIQUE, -- SHA-256 of the challenge token
    attempts INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sso_states (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    state_hash TEXT NOT NULL UNIQUE, -- SHA-256; single-use, 10-minute expiry
    nonce_hash TEXT NOT NULL,
    code_verifier_enc TEXT NOT NULL, -- encrypted PKCE verifier
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS api_keys (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organisation_id INTEGER NOT NULL REFERENCES organisations(id),
    created_by INTEGER NOT NULL REFERENCES users(id),
    name TEXT NOT NULL,
    key_hash TEXT NOT NULL UNIQUE,
    key_prefix TEXT NOT NULL,
    scopes_json TEXT NOT NULL DEFAULT '["ingest:write"]',
    created_at TEXT NOT NULL,
    expires_at TEXT,
    revoked_at TEXT,
    last_used_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_api_keys_org ON api_keys(organisation_id);
CREATE TABLE IF NOT EXISTS alert_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organisation_id INTEGER NOT NULL REFERENCES organisations(id),
    incident_id INTEGER REFERENCES incidents(id),
    api_key_id INTEGER REFERENCES api_keys(id),
    fingerprint TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'webhook',
    service TEXT, title TEXT, severity TEXT,
    event_count INTEGER NOT NULL DEFAULT 1,
    secret_detected INTEGER NOT NULL DEFAULT 0,
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_alerts_org_fp
    ON alert_events(organisation_id, fingerprint, id DESC);
CREATE TABLE IF NOT EXISTS outbox (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organisation_id INTEGER NOT NULL REFERENCES organisations(id),
    kind TEXT NOT NULL DEFAULT 'retain',
    memory_key TEXT,
    payload_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'done', 'failed')),
    attempts INTEGER NOT NULL DEFAULT 0,
    next_retry_at TEXT,
    last_error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_outbox_org_status
    ON outbox(organisation_id, status, id);
CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organisation_id INTEGER NOT NULL REFERENCES organisations(id),
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    detail TEXT,
    incident_id INTEGER REFERENCES incidents(id),
    is_read INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    read_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_notifications_user
    ON notifications(organisation_id, user_id, is_read, id DESC);
CREATE TABLE IF NOT EXISTS service_dependencies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organisation_id INTEGER NOT NULL REFERENCES organisations(id),
    service TEXT NOT NULL,
    depends_on TEXT NOT NULL,
    criticality TEXT NOT NULL DEFAULT 'medium',
    note TEXT NOT NULL DEFAULT '',
    created_by INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL,
    UNIQUE (organisation_id, service, depends_on)
);
CREATE INDEX IF NOT EXISTS idx_deps_org ON service_dependencies(organisation_id);
CREATE TABLE IF NOT EXISTS saved_views (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organisation_id INTEGER NOT NULL REFERENCES organisations(id),
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    filters_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (organisation_id, user_id, name)
);
CREATE TABLE IF NOT EXISTS runbooks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organisation_id INTEGER NOT NULL REFERENCES organisations(id),
    title TEXT NOT NULL,
    service TEXT NOT NULL DEFAULT '',
    steps_json TEXT NOT NULL DEFAULT '[]',
    guardrails TEXT NOT NULL DEFAULT '',
    is_starter INTEGER NOT NULL DEFAULT 0,
    created_by INTEGER REFERENCES users(id),
    created_by_name TEXT, created_by_email TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_runbooks_org ON runbooks(organisation_id);
CREATE TABLE IF NOT EXISTS runbook_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organisation_id INTEGER NOT NULL REFERENCES organisations(id),
    runbook_id INTEGER NOT NULL REFERENCES runbooks(id),
    incident_id INTEGER REFERENCES incidents(id),
    outcome_state TEXT NOT NULL,
    raw_outcome TEXT,
    minutes REAL,
    notes TEXT NOT NULL DEFAULT '',
    confirmed_by_name TEXT, confirmed_by_email TEXT,
    memory_key TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_runbook_runs_org
    ON runbook_runs(organisation_id, runbook_id, id DESC);
CREATE TABLE IF NOT EXISTS postmortems (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organisation_id INTEGER NOT NULL REFERENCES organisations(id),
    incident_id INTEGER NOT NULL REFERENCES incidents(id),
    summary TEXT NOT NULL DEFAULT '',
    root_cause TEXT NOT NULL DEFAULT '',
    what_worked TEXT NOT NULL DEFAULT '',
    what_failed TEXT NOT NULL DEFAULT '',
    action_items_json TEXT NOT NULL DEFAULT '[]',
    markdown TEXT NOT NULL DEFAULT '',
    learning_status TEXT NOT NULL DEFAULT 'local_only',
    memory_key TEXT,
    created_by INTEGER REFERENCES users(id),
    created_by_name TEXT, created_by_email TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (organisation_id, incident_id)
);
CREATE INDEX IF NOT EXISTS idx_postmortems_org ON postmortems(organisation_id);
CREATE INDEX IF NOT EXISTS idx_incidents_org_fp
    ON incidents(organisation_id, fingerprint);
CREATE INDEX IF NOT EXISTS idx_incidents_org_stage
    ON incidents(organisation_id, workflow_stage);

CREATE TABLE IF NOT EXISTS security_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organisation_id INTEGER NOT NULL REFERENCES organisations(id),
    kind TEXT NOT NULL, severity TEXT NOT NULL DEFAULT 'Medium',
    classification TEXT NOT NULL DEFAULT 'suspicious',
    title TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '',
    actor_email TEXT, status TEXT NOT NULL DEFAULT 'open',
    created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_secevents_org ON security_events(organisation_id, id DESC);
CREATE TABLE IF NOT EXISTS predictions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organisation_id INTEGER NOT NULL REFERENCES organisations(id),
    service TEXT NOT NULL, risk_level TEXT NOT NULL DEFAULT 'Medium',
    status TEXT NOT NULL DEFAULT 'open',
    signals_json TEXT NOT NULL DEFAULT '[]',
    preventive_action TEXT NOT NULL DEFAULT '',
    outcome_note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
    UNIQUE (organisation_id, service));
CREATE TABLE IF NOT EXISTS twin_scenarios (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organisation_id INTEGER NOT NULL REFERENCES organisations(id),
    service TEXT NOT NULL, failure_type TEXT NOT NULL,
    result_json TEXT NOT NULL DEFAULT '{}',
    created_by INTEGER REFERENCES users(id), created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS deployment_assessments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organisation_id INTEGER NOT NULL REFERENCES organisations(id),
    service TEXT NOT NULL DEFAULT '', risk_level TEXT NOT NULL,
    warnings_json TEXT NOT NULL DEFAULT '[]',
    diff_excerpt TEXT NOT NULL DEFAULT '',
    created_by INTEGER REFERENCES users(id), created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS quality_checks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organisation_id INTEGER NOT NULL REFERENCES organisations(id),
    name TEXT NOT NULL, status TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '', service TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_quality_org ON quality_checks(organisation_id, id DESC);
CREATE TABLE IF NOT EXISTS cost_observations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organisation_id INTEGER NOT NULL REFERENCES organisations(id),
    service TEXT NOT NULL, amount REAL NOT NULL,
    currency TEXT NOT NULL DEFAULT 'USD',
    source TEXT NOT NULL DEFAULT 'manual',
    simulated INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS team_tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organisation_id INTEGER NOT NULL REFERENCES organisations(id),
    title TEXT NOT NULL, incident_id INTEGER REFERENCES incidents(id),
    assignee_email TEXT, status TEXT NOT NULL DEFAULT 'open',
    created_by INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS team_notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organisation_id INTEGER NOT NULL REFERENCES organisations(id),
    kind TEXT NOT NULL DEFAULT 'decision', title TEXT NOT NULL,
    body TEXT NOT NULL DEFAULT '', service TEXT NOT NULL DEFAULT '',
    created_by INTEGER REFERENCES users(id),
    created_by_name TEXT, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS graph_edges (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organisation_id INTEGER NOT NULL REFERENCES organisations(id),
    source TEXT NOT NULL, target TEXT NOT NULL, relation TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (organisation_id, source, target, relation));
CREATE TABLE IF NOT EXISTS autopilot_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organisation_id INTEGER NOT NULL REFERENCES organisations(id),
    level TEXT NOT NULL, service TEXT,
    status TEXT NOT NULL DEFAULT 'planned',
    actor_email TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS autopilot_steps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL REFERENCES autopilot_runs(id),
    organisation_id INTEGER NOT NULL REFERENCES organisations(id),
    module TEXT NOT NULL, phase TEXT NOT NULL,
    action TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
    evidence TEXT NOT NULL DEFAULT '', verification TEXT NOT NULL DEFAULT '',
    rollback TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS trust_decisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organisation_id INTEGER NOT NULL REFERENCES organisations(id),
    recommendation TEXT NOT NULL, service TEXT NOT NULL DEFAULT '',
    evidence_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'unresolved',
    challenge_note TEXT NOT NULL DEFAULT '',
    revised_recommendation TEXT NOT NULL DEFAULT '',
    outcome TEXT NOT NULL DEFAULT '',
    created_by INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS backup_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organisation_id INTEGER NOT NULL REFERENCES organisations(id),
    location TEXT NOT NULL DEFAULT '', size_bytes INTEGER,
    integrity TEXT NOT NULL DEFAULT 'unknown',
    encrypted INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'recorded',
    created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS restore_tests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organisation_id INTEGER NOT NULL REFERENCES organisations(id),
    result TEXT NOT NULL, integrity TEXT NOT NULL DEFAULT '',
    duration_ms INTEGER, detail TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS gameday_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organisation_id INTEGER NOT NULL REFERENCES organisations(id),
    scenario TEXT NOT NULL, service TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active',
    evaluation_json TEXT NOT NULL DEFAULT '{}',
    score REAL, created_by INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS business_profiles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organisation_id INTEGER NOT NULL REFERENCES organisations(id),
    service TEXT NOT NULL, business_function TEXT NOT NULL DEFAULT '',
    hourly_value_estimate REAL, currency TEXT NOT NULL DEFAULT 'USD',
    UNIQUE (organisation_id, service));
CREATE TABLE IF NOT EXISTS drift_observations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organisation_id INTEGER NOT NULL REFERENCES organisations(id),
    component TEXT NOT NULL, expected TEXT NOT NULL DEFAULT '',
    observed TEXT NOT NULL DEFAULT '', risk_level TEXT NOT NULL DEFAULT 'Low',
    status TEXT NOT NULL DEFAULT 'open', created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS governance_policies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organisation_id INTEGER NOT NULL REFERENCES organisations(id),
    action TEXT NOT NULL, required_role TEXT NOT NULL DEFAULT 'admin',
    approvals_required INTEGER NOT NULL DEFAULT 1,
    UNIQUE (organisation_id, action));
CREATE TABLE IF NOT EXISTS router_decisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organisation_id INTEGER NOT NULL REFERENCES organisations(id),
    task_type TEXT NOT NULL, provider TEXT NOT NULL, model TEXT NOT NULL DEFAULT '',
    reason TEXT NOT NULL DEFAULT '', fallback_used INTEGER NOT NULL DEFAULT 0,
    sensitivity TEXT NOT NULL DEFAULT 'internal', created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS integrations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organisation_id INTEGER NOT NULL REFERENCES organisations(id),
    provider TEXT NOT NULL, kind TEXT NOT NULL DEFAULT 'webhook',
    status TEXT NOT NULL DEFAULT 'not_connected',
    detail TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS shadow_observations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organisation_id INTEGER NOT NULL REFERENCES organisations(id),
    service TEXT NOT NULL DEFAULT '', recommendation TEXT NOT NULL,
    risk_level TEXT NOT NULL DEFAULT 'Medium',
    evaluation TEXT NOT NULL DEFAULT 'pending',
    outcome_note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS memory_corrections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organisation_id INTEGER NOT NULL REFERENCES organisations(id),
    incident_id INTEGER, original_belief TEXT NOT NULL DEFAULT '',
    corrected_belief TEXT NOT NULL, reason TEXT NOT NULL DEFAULT '',
    created_by INTEGER REFERENCES users(id), created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS knowledge_imports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organisation_id INTEGER NOT NULL REFERENCES organisations(id),
    kind TEXT NOT NULL, title TEXT NOT NULL,
    classification TEXT NOT NULL DEFAULT 'unclassified',
    redacted_excerpt TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'validated_local_only',
    created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS demo_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    organisation_id INTEGER NOT NULL REFERENCES organisations(id),
    mode TEXT NOT NULL DEFAULT 'simulated',
    status TEXT NOT NULL DEFAULT 'running',
    step_index INTEGER NOT NULL DEFAULT 0,
    steps_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL);

"""


# Columns added after the base schema; migration adds any that are
# missing on an older database file (fresh files get them from _SCHEMA).
_MIGRATION_COLUMNS = {
    "incidents": {"payload_hash": "TEXT",
                  "created_by_name": "TEXT", "created_by_email": "TEXT",
                  "scenario_id": "TEXT", "arc": "TEXT",
                  "symptoms": "TEXT NOT NULL DEFAULT ''",
                  "description": "TEXT NOT NULL DEFAULT ''",
                  "environment": "TEXT NOT NULL DEFAULT 'unspecified'",
                  "severity": "TEXT NOT NULL DEFAULT 'unspecified'",
                  "occurred_at": "TEXT", "client_request_id": "TEXT",
                  "recent_change": "TEXT NOT NULL DEFAULT ''",
                  "logs_json": "TEXT NOT NULL DEFAULT '[]'",
                  "status": "TEXT NOT NULL DEFAULT 'open'",
                  "updated_at_text": "TEXT",
                  "assignee_id": "INTEGER", "assignee_name": "TEXT",
                  "assignee_email": "TEXT", "priority": "TEXT",
                  "workflow_stage": "TEXT NOT NULL DEFAULT 'new'",
                  "sla_due_at": "TEXT", "acknowledged_at": "TEXT",
                  "escalated_at": "TEXT",
                  "escalation_level": "INTEGER NOT NULL DEFAULT 0",
                  "source": "TEXT NOT NULL DEFAULT 'manual'",
                  "fingerprint": "TEXT"},
    "organisations": {"mfa_required": "INTEGER NOT NULL DEFAULT 0",
                      "retention_days": "INTEGER NOT NULL DEFAULT 365"},
    "sessions": {"user_agent": "TEXT", "last_seen_at": "TEXT"},
    "incident_memories": {
        "payload_hash": "TEXT", "outcome_state": "TEXT",
        "environment": "TEXT", "evidence": "TEXT",
        "confirmed_by_name": "TEXT", "confirmed_by_email": "TEXT",
        "confirmed_at": "TEXT", "source_incident_id": "INTEGER",
        "client_request_id": "TEXT"},
    "actions": {"attempted_by_name": "TEXT", "attempted_by_email": "TEXT",
                "attempted_at": "TEXT", "confirmed_by_name": "TEXT",
                "confirmed_by_email": "TEXT", "confirmed_at": "TEXT",
                "evidence": "TEXT NOT NULL DEFAULT ''",
                "memory_key": "TEXT", "updated_at_text": "TEXT"},
    "incidents_extra": {},
    "users": {"auth_provider": "TEXT NOT NULL DEFAULT 'password'",
              "sso_issuer": "TEXT", "sso_subject": "TEXT",
              "mfa_enabled": "INTEGER NOT NULL DEFAULT 0",
              "mfa_secret_enc": "TEXT", "mfa_pending_secret_enc": "TEXT",
              "mfa_last_counter": "INTEGER NOT NULL DEFAULT -1"},
}
_EXPECTED_TABLES = {
    "organisations", "users", "sessions", "incidents",
    "incident_memories", "notes", "actions", "timeline", "audit",
    "schema_migrations", "ml_models", "ml_evaluations", "ml_predictions",
    "mfa_recovery_codes", "mfa_challenges", "sso_states",
    "api_keys", "alert_events", "outbox", "notifications",
    "service_dependencies", "saved_views", "runbooks", "runbook_runs",
    "postmortems", "security_events", "predictions",
    "twin_scenarios", "deployment_assessments", "quality_checks",
    "cost_observations", "team_tasks", "team_notes", "graph_edges",
    "autopilot_runs", "autopilot_steps", "trust_decisions",
    "backup_records", "restore_tests", "gameday_sessions",
    "business_profiles", "drift_observations", "governance_policies",
    "router_decisions", "integrations", "shadow_observations",
    "memory_corrections", "knowledge_imports", "demo_runs"}


def _canonical_id(value):
    """Strict id parsing: '01', '+1', ' 1 ', '1_0' are not ids."""
    if isinstance(value, bool):
        return -1
    if isinstance(value, int):
        return value
    if isinstance(value, str) and re.fullmatch(r"[0-9]+", value) \
            and str(int(value)) == value:
        return int(value)
    return -1


def payload_hash(payload):
    return hashlib.sha256(json.dumps(
        payload, sort_keys=True, default=str).encode()).hexdigest()


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class StoreError(RuntimeError):
    def __init__(self, message, status=502, retryable=False):
        super().__init__(message)
        self.status = status
        self.retryable = retryable


def _db_error(exc):
    """SQLite failure -> honest StoreError (no file contents, no payload)."""
    text = str(exc).lower()
    if "locked" in text or "busy" in text:
        return StoreError("The local SQLite database is busy (another write "
                          "is in progress). Wait a moment and retry once; "
                          "nothing was invented.", status=503, retryable=True)
    if ("not a database" in text or "malformed" in text
            or "corrupt" in text or "disk image" in text):
        return StoreError("The local SQLite database file is corrupt or is "
                          "not a database. Restore a backup or point "
                          "ATHRIX_DB_PATH at a new file; nothing was "
                          "invented in its place.", status=503)
    return StoreError(f"The local SQLite database is unavailable "
                      f"({type(exc).__name__}). Check ATHRIX_DB_PATH and "
                      "file permissions; nothing was invented.", status=503)


def _memory_from_row(row):
    row = dict(row or {})
    out = {k: row.get(k) for k in MEMORY_FIELDS}
    out["id"] = row.get("memory_key")
    out["simulated"] = bool(row.get("simulated", True))
    # Raw outcome preserved; mapped state derived for seed rows only.
    out["outcome_state"] = out.get("outcome_state") or state_for_raw(out.get("outcome"))
    out["outcome_label"] = label_for(out["outcome_state"])
    return out


def normalise_incident(row):
    out = {**INCIDENT_DEFAULTS, **dict(row or {})}
    out.pop("payload_hash", None)  # internal idempotency detail
    if "logs_json" in out:
        try:
            out["logs"] = json.loads(out.pop("logs_json") or "[]")
        except ValueError:
            out["logs"] = []
    out["description"] = out.get("description") or out.get("symptoms") or ""
    out["updated_at_text"] = out.get("updated_at_text") or out.get("created_at_text")
    out["logs"] = out.get("logs") if isinstance(out.get("logs"), list) else []
    out["workflow_stage"] = out.get("workflow_stage") or "new"
    out["priority"] = out.get("priority") or priority_for(out.get("severity"))
    out["source"] = out.get("source") or "manual"
    out["escalation_level"] = int(out.get("escalation_level") or 0)
    if not out.get("sla_due_at") and out.get("created_at_text"):
        out["sla_due_at"] = sla_due_for(out["created_at_text"],
                                        out.get("severity"))
    out["sla"] = sla_payload(out)
    return out


def _normalise_action(row):
    out = dict(row or {})
    out["dangerous"] = bool(out.get("dangerous"))
    out["state_label"] = label_for(out.get("state"))
    return out


def _hash_password(password, salt=None, iterations=PBKDF2_ITERATIONS):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(),
                                 bytes.fromhex(salt), iterations).hex()
    return salt, digest


def _token_hash(token):
    return hashlib.sha256((token or "").encode()).hexdigest()


def resolve_db_path(path=None):
    """Explicit arg, else $ATHRIX_DB_PATH, else repo-root athrix.db.
    A relative path is resolved against the repo root, not the cwd, so the
    app opens the same file however it was launched."""
    raw = path or os.getenv("ATHRIX_DB_PATH")
    if not raw:
        raw = (DEFAULT_DB_PATH if DEFAULT_DB_PATH.exists()
               or not _LEGACY_DB_PATH.exists() else _LEGACY_DB_PATH)
    p = Path(raw).expanduser()
    return p if p.is_absolute() else _REPO_ROOT / p


class SQLiteStore:
    """Persistent structured store. Same method shapes the API always used;
    every method is one transaction against the local database file."""
    mode = "sqlite"
    is_mock = False  # real persistent data, never a mock

    def _restrict_permissions(self):
        # DB holds password/session hashes + incident text: owner-only.
        for suffix in ("", "-wal", "-shm", "-journal"):
            try:
                os.chmod(str(self.path) + suffix, 0o600)
            except OSError:
                pass  # e.g. Windows ACLs; documented in SECURITY.md

    def __init__(self, path=None, session_ttl_seconds=SESSION_TTL_SECONDS):
        self.path = resolve_db_path(path)
        self.session_ttl_seconds = session_ttl_seconds
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self._connect(write=True) as conn:
                version = conn.execute("PRAGMA user_version").fetchone()[0]
                if version > SCHEMA_VERSION:
                    raise StoreError(
                        f"Database schema version {version} is newer than "
                        f"this build supports ({SCHEMA_VERSION}); refusing "
                        "to downgrade it. Use the newer build or restore "
                        "a backup.", status=503)
                # Tables first (no indexes on possibly-missing columns),
                # then add missing columns, then the full schema script
                # creates indexes. All inside this write transaction.
                schema_sql = "\n".join(
                    line.split("--")[0] for line in _SCHEMA.splitlines())
                for stmt in schema_sql.split(";"):
                    if "CREATE TABLE" in stmt:
                        conn.execute(stmt)
                for table, columns in _MIGRATION_COLUMNS.items():
                    if table not in _EXPECTED_TABLES:
                        continue
                    have = {r[1] for r in conn.execute(
                        f"PRAGMA table_info({table})")}
                    for col, decl in columns.items():
                        if col not in have:
                            conn.execute(
                                f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
                for stmt in schema_sql.split(";"):
                    if "CREATE INDEX" in stmt or "CREATE UNIQUE INDEX" in stmt:
                        conn.execute(stmt)
                # v5 backfill for pre-existing rows (idempotent).
                conn.execute("UPDATE incidents SET workflow_stage='new' "
                             "WHERE workflow_stage IS NULL OR workflow_stage=''")
                conn.execute("UPDATE incidents SET source='manual' "
                             "WHERE source IS NULL OR source=''")
                conn.execute("UPDATE incidents SET escalation_level=0 "
                             "WHERE escalation_level IS NULL")
                for sev, prio in PRIORITY_FOR_SEVERITY.items():
                    conn.execute("UPDATE incidents SET priority=? WHERE "
                                 "(priority IS NULL OR priority='') "
                                 "AND severity=?", (prio, sev))
                conn.execute("UPDATE incidents SET priority='P3' WHERE "
                             "priority IS NULL OR priority=''")
                for sev, hours in SLA_HOURS.items():
                    conn.execute(
                        "UPDATE incidents SET sla_due_at=strftime("
                        "'%Y-%m-%dT%H:%M:%SZ', created_at_text, ?) "
                        "WHERE sla_due_at IS NULL AND severity=?",
                        (f"+{hours} hours", sev))
                conn.execute(
                    "UPDATE incidents SET sla_due_at=strftime("
                    "'%Y-%m-%dT%H:%M:%SZ', created_at_text, '+24 hours') "
                    "WHERE sla_due_at IS NULL")
                conn.execute("UPDATE organisations SET mfa_required=0 "
                             "WHERE mfa_required IS NULL")
                conn.execute("UPDATE organisations SET retention_days=365 "
                             "WHERE retention_days IS NULL")
                for v, name in ((1, "base-schema"), (2, "ml-pattern-tables"),
                                (3, "idempotency-payload-hash"),
                                (4, "mfa-sso"),
                                (5, "advanced-operations"),
                                (6, "master-platform"),
                                (7, "enterprise-expansion"),
                                (8, "final-trust-upgrade")):
                    if version < v:
                        conn.execute(
                            "INSERT OR IGNORE INTO schema_migrations "
                            "(version, name, applied_at) VALUES (?, ?, ?)",
                            (v, name, now_iso()))
                conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        except StoreError:
            raise
        except (sqlite3.Error, OSError) as e:
            raise _db_error(e) from e
        self._restrict_permissions()
        # No hard-coded account of any kind: users sign up fresh
        # (seed_demo on signup still loads the simulated stories).

    @contextmanager
    def _connect(self, write=False):
        try:
            conn = sqlite3.connect(self.path, timeout=5.0,
                                   isolation_level=None)  # explicit BEGIN below
        except sqlite3.Error as e:
            raise _db_error(e) from e
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("PRAGMA busy_timeout = 5000")
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA synchronous = NORMAL")
            conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield conn
            if conn.in_transaction:  # executescript (schema) commits itself
                conn.execute("COMMIT")
        except StoreError:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        except sqlite3.Error as e:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise _db_error(e) from e
        finally:
            conn.close()

    def ping(self):
        """Real local check for /api/health: the file opens and the schema
        is readable. Raises an honest 503 otherwise."""
        with self._connect() as conn:
            tables = {r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'")}
            version = conn.execute("PRAGMA user_version").fetchone()[0]
        missing = _EXPECTED_TABLES - tables
        if missing or version != SCHEMA_VERSION:
            raise StoreError(
                "Local SQLite schema is incomplete "
                f"(missing tables: {sorted(missing) or 'none'}, "
                f"schema_version={version}); restore a backup or point "
                "ATHRIX_DB_PATH at a new file.", status=503)
        return True

    # ---------------- auth ----------------

    @staticmethod
    def _public_user(u):
        return {k: u[k] for k in ("id", "name", "email", "role", "organisation_id")}

    @staticmethod
    def _org(conn, org_id):
        org = dict(conn.execute("SELECT * FROM organisations WHERE id = ?",
                                (org_id,)).fetchone())
        org["mfa_required"] = bool(org.get("mfa_required"))
        org["retention_days"] = int(org.get("retention_days") or 365)
        return org

    def _new_session(self, conn, user_id, user_agent=None):
        token = secrets.token_urlsafe(32)
        now = datetime.now(timezone.utc)
        stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
        conn.execute(
            "INSERT INTO sessions (user_id, token_hash, created_at, "
            "expires_at, user_agent, last_seen_at) VALUES (?, ?, ?, ?, ?, ?)",
            (user_id, _token_hash(token), stamp,
             (now + timedelta(seconds=self.session_ttl_seconds)
              ).strftime("%Y-%m-%dT%H:%M:%SZ"),
             (user_agent or "")[:300] or None, stamp))
        return token  # only its SHA-256 hash is stored

    def signup(self, name, email, password, org_name, user_agent=None):
        email = email.strip().lower()
        with self._connect(write=True) as conn:
            if conn.execute("SELECT 1 FROM users WHERE email = ?",
                            (email,)).fetchone():
                _hash_password(password)  # equalise timing
                raise StoreError(
                    "Could not create an account with those details. "
                    "If you already have an account, sign in instead.",
                    status=400)
            now = now_iso()
            org_id = conn.execute(
                "INSERT INTO organisations (name, created_at_text) VALUES (?, ?)",
                (org_name, now)).lastrowid
            salt, digest = _hash_password(password)
            user_id = conn.execute(
                "INSERT INTO users (organisation_id, name, email, role, "
                "password_salt, password_hash, password_iterations, "
                "created_at_text) VALUES (?, ?, ?, 'owner', ?, ?, ?, ?)",
                (org_id, name, email, salt, digest, PBKDF2_ITERATIONS,
                 now)).lastrowid
            user = dict(conn.execute("SELECT * FROM users WHERE id = ?",
                                     (user_id,)).fetchone())
            return {"token": self._new_session(conn, user_id, user_agent),
                    "user": self._public_user(user),
                    "organisation": self._org(conn, org_id),
                    "mfa_enrollment_required": False}

    def login(self, email, password, user_agent=None):
        with self._connect(write=True) as conn:
            row = conn.execute("SELECT * FROM users WHERE email = ?",
                               (email.strip().lower(),)).fetchone()
            if row is None:
                _hash_password(password)  # same work as a real check
                raise StoreError("Email or password is incorrect.", status=401)
            user = dict(row)
            if not hmac.compare_digest(
                    _hash_password(password, user["password_salt"],
                                   user["password_iterations"])[1],
                    user["password_hash"]):
                raise StoreError("Email or password is incorrect.", status=401)
            conn.execute("DELETE FROM sessions WHERE expires_at <= ?",
                         (now_iso(),))
            if user["password_iterations"] < PBKDF2_ITERATIONS:
                salt, digest = _hash_password(password)
                conn.execute(
                    "UPDATE users SET password_salt=?, password_hash=?, "
                    "password_iterations=? WHERE id=?",
                    (salt, digest, PBKDF2_ITERATIONS, user["id"]))
            if user.get("mfa_enabled"):
                # Password alone is not enough: no session yet, only a
                # short-lived single-use challenge for the second factor.
                return {"mfa_required": True,
                        "challenge_token": self._new_mfa_challenge(
                            conn, user["id"]),
                        "note": "Enter the 6-digit code from your "
                                "authenticator app, or a recovery code."}
            return self._session_result(conn, user, user_agent)

    def _session_result(self, conn, user, user_agent=None):
        conn.execute("DELETE FROM sessions WHERE expires_at <= ?",
                     (now_iso(),))
        # Cap live sessions per user (oldest revoked first).
        conn.execute(
            "DELETE FROM sessions WHERE user_id=? AND id NOT IN "
            "(SELECT id FROM sessions WHERE user_id=? "
            "ORDER BY id DESC LIMIT 4)", (user["id"], user["id"]))
        org = self._org(conn, user["organisation_id"])
        # Org MFA policy (SEC-01): session is enrolment-restricted by
        # the API middleware until MFA is enabled; see session_access.
        return {"token": self._new_session(conn, user["id"], user_agent),
                "user": self._public_user(user),
                "organisation": org,
                "mfa_enrollment_required": bool(
                    org.get("mfa_required") and not user.get("mfa_enabled"))}

    # ---------------- MFA (TOTP) ----------------

    def _new_mfa_challenge(self, conn, user_id):
        token = secrets.token_urlsafe(32)
        now = datetime.now(timezone.utc)
        conn.execute("DELETE FROM mfa_challenges WHERE user_id=? OR "
                     "expires_at<=?", (user_id, now_iso()))
        conn.execute(
            "INSERT INTO mfa_challenges (user_id, token_hash, attempts, "
            "created_at, expires_at) VALUES (?, ?, 0, ?, ?)",
            (user_id, _token_hash(token),
             now.strftime("%Y-%m-%dT%H:%M:%SZ"),
             (now + timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ")))
        return token

    def _check_mfa_code(self, conn, user, code):
        """True if code is a fresh TOTP or an unused recovery code.
        Consumes whichever matched (replay / single-use)."""
        code = "".join((code or "").split())
        if len(code) == 6 and code.isdigit() and user.get("mfa_secret_enc"):
            try:
                secret = _mfa.decrypt_secret(self.path,
                                             user["mfa_secret_enc"])
            except ValueError:
                raise StoreError(
                    "MFA secret cannot be decrypted on this server "
                    "(encryption key changed?). An administrator must "
                    "reset MFA for this account.", status=503)
            counter = _mfa.verify_totp(
                secret, code, last_counter=user.get("mfa_last_counter", -1))
            if counter is not None:
                conn.execute("UPDATE users SET mfa_last_counter=? "
                             "WHERE id=?", (counter, user["id"]))
                return True
            return False
        # Recovery code: atomic single-use consumption.
        cur = conn.execute(
            "UPDATE mfa_recovery_codes SET used_at=? WHERE user_id=? "
            "AND code_hash=? AND used_at IS NULL",
            (now_iso(), user["id"], _mfa.recovery_code_hash(code)))
        return cur.rowcount == 1

    def mfa_verify_login(self, challenge_token, code):
        # Attempt counting commits in its OWN transaction first: the
        # verification transaction below rolls back on failure, which
        # would otherwise erase the attempt count and defeat the cap.
        with self._connect(write=True) as conn:
            row = conn.execute(
                "SELECT id, attempts FROM mfa_challenges WHERE "
                "token_hash=? AND expires_at>?",
                (_token_hash(challenge_token), now_iso())).fetchone()
            if row is None:
                raise StoreError("This sign-in attempt has expired. "
                                 "Sign in again.", status=401)
            if row["attempts"] >= 5:
                conn.execute("DELETE FROM mfa_challenges WHERE id=?",
                             (row["id"],))
                conn.execute("COMMIT")
                raise StoreError("Too many incorrect codes. Sign in "
                                 "again.", status=429)
            conn.execute("UPDATE mfa_challenges SET attempts=attempts+1 "
                         "WHERE id=?", (row["id"],))
        with self._connect(write=True) as conn:
            row = conn.execute(
                "SELECT u.*, c.id AS challenge_id "
                "FROM mfa_challenges c "
                "JOIN users u ON u.id=c.user_id WHERE c.token_hash=? "
                "AND c.expires_at>?", (_token_hash(challenge_token),
                                       now_iso())).fetchone()
            if row is None:
                raise StoreError("This sign-in attempt has expired. "
                                 "Sign in again.", status=401)
            user = dict(row)
            if not user.get("mfa_enabled") or not self._check_mfa_code(
                    conn, user, code):
                raise StoreError("That code is incorrect.", status=401)
            conn.execute("DELETE FROM mfa_challenges WHERE id=?",
                         (user["challenge_id"],))
            return self._session_result(conn, user)

    def _verify_password(self, user, password):
        if user.get("auth_provider") == "sso":
            return  # no local password exists; session + code gate instead
        if not hmac.compare_digest(
                _hash_password(password or "", user["password_salt"],
                               user["password_iterations"])[1],
                user["password_hash"]):
            raise StoreError("Password is incorrect.", status=401)

    def mfa_status(self, token):
        with self._connect() as conn:
            u = self._user(conn, token)
            remaining = conn.execute(
                "SELECT COUNT(*) FROM mfa_recovery_codes WHERE user_id=? "
                "AND used_at IS NULL", (u["id"],)).fetchone()[0]
            return {"mfa_enabled": bool(u.get("mfa_enabled")),
                    "auth_provider": u.get("auth_provider") or "password",
                    "recovery_codes_remaining": remaining}

    def mfa_enroll(self, token, password):
        """Start enrolment: pending secret only; nothing is active
        until mfa_confirm proves the authenticator works."""
        with self._connect(write=True) as conn:
            u = self._user(conn, token)
            self._verify_password(u, password)
            if u.get("mfa_enabled"):
                raise StoreError("MFA is already enabled. Disable it "
                                 "first to re-enrol.", status=409)
            secret = _mfa.new_secret()
            conn.execute(
                "UPDATE users SET mfa_pending_secret_enc=? WHERE id=?",
                (_mfa.encrypt_secret(self.path, secret), u["id"]))
            return {"secret": secret,
                    "otpauth_uri": _mfa.otpauth_uri(secret, u["email"]),
                    "note": "Add this secret to your authenticator app, "
                            "then confirm with a 6-digit code. The "
                            "secret is shown only now."}

    def _issue_recovery_codes(self, conn, user_id):
        conn.execute("DELETE FROM mfa_recovery_codes WHERE user_id=?",
                     (user_id,))
        codes = _mfa.new_recovery_codes(10)
        for code in codes:
            conn.execute(
                "INSERT INTO mfa_recovery_codes (user_id, code_hash, "
                "created_at) VALUES (?, ?, ?)",
                (user_id, _mfa.recovery_code_hash(code), now_iso()))
        return codes

    def mfa_confirm(self, token, code):
        with self._connect(write=True) as conn:
            u = self._user(conn, token)
            if u.get("mfa_enabled"):
                raise StoreError("MFA is already enabled.", status=409)
            if not u.get("mfa_pending_secret_enc"):
                raise StoreError("Start MFA enrolment first.", status=400)
            try:
                secret = _mfa.decrypt_secret(
                    self.path, u["mfa_pending_secret_enc"])
            except ValueError:
                raise StoreError("Pending MFA secret cannot be "
                                 "decrypted; start enrolment again.",
                                 status=503)
            counter = _mfa.verify_totp(secret, code)
            if counter is None:
                raise StoreError("That code is incorrect. Check the "
                                 "authenticator app and try again.",
                                 status=401)
            conn.execute(
                "UPDATE users SET mfa_enabled=1, mfa_secret_enc=?, "
                "mfa_pending_secret_enc=NULL, mfa_last_counter=? "
                "WHERE id=?",
                (u["mfa_pending_secret_enc"], counter, u["id"]))
            codes = self._issue_recovery_codes(conn, u["id"])
            # Other sessions were created without MFA: revoke them.
            conn.execute("DELETE FROM sessions WHERE user_id=? AND "
                         "token_hash<>?", (u["id"], _token_hash(token)))
            return {"mfa_enabled": True, "recovery_codes": codes,
                    "note": "Save these recovery codes somewhere safe. "
                            "Each works once; they are shown only now. "
                            "Other sessions were signed out."}

    def mfa_disable(self, token, password, code):
        with self._connect(write=True) as conn:
            u = self._user(conn, token)
            self._verify_password(u, password)
            if not u.get("mfa_enabled"):
                raise StoreError("MFA is not enabled.", status=400)
            if not self._check_mfa_code(conn, u, code):
                raise StoreError("That code is incorrect.", status=401)
            conn.execute(
                "UPDATE users SET mfa_enabled=0, mfa_secret_enc=NULL, "
                "mfa_pending_secret_enc=NULL, mfa_last_counter=-1 "
                "WHERE id=?", (u["id"],))
            conn.execute("DELETE FROM mfa_recovery_codes WHERE user_id=?",
                         (u["id"],))
            conn.execute("DELETE FROM sessions WHERE user_id=? AND "
                         "token_hash<>?", (u["id"], _token_hash(token)))
            return {"mfa_enabled": False,
                    "note": "MFA disabled. Other sessions were signed out."}

    def mfa_regenerate_recovery(self, token, password, code):
        with self._connect(write=True) as conn:
            u = self._user(conn, token)
            self._verify_password(u, password)
            if not u.get("mfa_enabled"):
                raise StoreError("MFA is not enabled.", status=400)
            if not self._check_mfa_code(conn, u, code):
                raise StoreError("That code is incorrect.", status=401)
            codes = self._issue_recovery_codes(conn, u["id"])
            return {"recovery_codes": codes,
                    "note": "Old recovery codes no longer work. Save "
                            "these; they are shown only now."}

    # ---------------- SSO (OIDC) ----------------

    def sso_begin(self, state, nonce, code_verifier):
        now = datetime.now(timezone.utc)
        with self._connect(write=True) as conn:
            conn.execute("DELETE FROM sso_states WHERE expires_at<=?",
                         (now_iso(),))
            conn.execute(
                "INSERT INTO sso_states (state_hash, nonce_hash, "
                "code_verifier_enc, created_at, expires_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (_token_hash(state),
                 hashlib.sha256(nonce.encode()).hexdigest(),
                 _mfa.encrypt_secret(self.path, code_verifier),
                 now.strftime("%Y-%m-%dT%H:%M:%SZ"),
                 (now + timedelta(minutes=10))
                 .strftime("%Y-%m-%dT%H:%M:%SZ")))

    def sso_consume_state(self, state):
        """Single-use: the row is deleted whether or not the rest of
        the flow succeeds."""
        with self._connect(write=True) as conn:
            row = conn.execute(
                "SELECT * FROM sso_states WHERE state_hash=? AND "
                "expires_at>?", (_token_hash(state), now_iso())).fetchone()
            if row is None:
                raise StoreError("This SSO sign-in attempt has expired "
                                 "or was already used. Start again.",
                                 status=401)
            conn.execute("DELETE FROM sso_states WHERE id=?",
                         (row["id"],))
            return {"nonce_hash": row["nonce_hash"],
                    "code_verifier": _mfa.decrypt_secret(
                        self.path, row["code_verifier_enc"])}

    def sso_login(self, issuer, claims, cfg):
        """Account rules (see recallops/sso.py). Returns a session
        result, or an MFA challenge if that user enabled MFA."""
        subject = claims["sub"]
        email = (claims.get("email") or "").strip().lower()
        name = (claims.get("name") or email.split("@")[0] or "SSO user")
        with self._connect(write=True) as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE sso_issuer=? AND "
                "sso_subject=?", (issuer, subject)).fetchone()
            if row is None and email:
                existing = conn.execute(
                    "SELECT * FROM users WHERE email=?",
                    (email,)).fetchone()
                if existing is not None:
                    if not (cfg.get("link_by_email")
                            and claims.get("email_verified")
                            in (True, "true")):
                        raise StoreError(
                            "An account with this email already exists. "
                            "Sign in with your password, or ask an "
                            "administrator to link SSO. (Automatic "
                            "linking is off to prevent account "
                            "takeover.)", status=403)
                    conn.execute(
                        "UPDATE users SET sso_issuer=?, sso_subject=? "
                        "WHERE id=?", (issuer, subject, existing["id"]))
                    row = conn.execute("SELECT * FROM users WHERE id=?",
                                       (existing["id"],)).fetchone()
            if row is None:
                domain = email.rsplit("@", 1)[-1] if "@" in email else ""
                if not email or not cfg.get("auto_provision") or (
                        cfg.get("allowed_domains")
                        and domain not in cfg["allowed_domains"]):
                    raise StoreError(
                        "This SSO account is not authorised for "
                        "ATHRIX. Ask an administrator to provision "
                        "access.", status=403)
                if cfg.get("org_id"):
                    org = conn.execute(
                        "SELECT * FROM organisations WHERE id=?",
                        (_canonical_id(cfg["org_id"]),)).fetchone()
                    if org is None:
                        raise StoreError(
                            "Configured SSO organisation does not exist.",
                            status=503)
                    org_id = org["id"]
                else:
                    org_id = conn.execute(
                        "INSERT INTO organisations (name, "
                        "created_at_text) VALUES (?, ?)",
                        (domain or "SSO organisation", now_iso())
                        ).lastrowid
                # Random unknown password: SSO users cannot password-login.
                salt, digest = _hash_password(secrets.token_urlsafe(48))
                user_id = conn.execute(
                    "INSERT INTO users (organisation_id, name, email, "
                    "role, password_salt, password_hash, "
                    "password_iterations, created_at_text, auth_provider, "
                    "sso_issuer, sso_subject) VALUES "
                    "(?, ?, ?, 'member', ?, ?, ?, ?, 'sso', ?, ?)",
                    (org_id, name[:120], email, salt, digest,
                     PBKDF2_ITERATIONS, now_iso(), issuer,
                     subject)).lastrowid
                row = conn.execute("SELECT * FROM users WHERE id=?",
                                   (user_id,)).fetchone()
            user = dict(row)
            if user.get("mfa_enabled"):
                return {"mfa_required": True,
                        "challenge_token": self._new_mfa_challenge(
                            conn, user["id"])}
            return self._session_result(conn, user)

    def session_access(self, token):
        """Role + MFA-policy state for a session, or None if invalid.
        Used by the API middleware to enforce MFA-required enrolment
        restriction and RBAC centrally (SEC-01/SEC-02)."""
        if not token:
            return None
        with self._connect() as conn:
            row = conn.execute(
                "SELECT u.role, u.mfa_enabled, o.mfa_required AS org_mfa, "
                "s.id AS sid, s.last_seen_at, s.created_at "
                "FROM sessions s JOIN users u ON u.id=s.user_id "
                "JOIN organisations o ON o.id=u.organisation_id "
                "WHERE s.token_hash=? AND s.expires_at>?",
                (_token_hash(token), now_iso())).fetchone()
            if row is None:
                return None
            # SEC-14 idle timeout (hosted: ATHRIX_SESSION_IDLE_MINUTES)
            try:
                idle_min = int(os.getenv(
                    "ATHRIX_SESSION_IDLE_MINUTES", "0") or 0)
            except ValueError:
                idle_min = 0
            last = row["last_seen_at"] or row["created_at"]
            if idle_min > 0 and last:
                from datetime import datetime as _dt
                try:
                    seen = _dt.fromisoformat(
                        last.replace("Z", "+00:00"))
                    age = (datetime.now(timezone.utc)
                           - seen).total_seconds()
                except ValueError:
                    age = 0
                if age > idle_min * 60:
                    with self._connect(write=True) as w:
                        w.execute("DELETE FROM sessions WHERE id=?",
                                  (row["sid"],))
                    return None
            # touch last_seen at most once a minute
            try:
                from datetime import datetime as _dt2
                seen2 = _dt2.fromisoformat(
                    (last or "").replace("Z", "+00:00"))
                stale = (datetime.now(timezone.utc)
                         - seen2).total_seconds() > 60
            except Exception:
                stale = True
            if stale:
                try:
                    with self._connect(write=True) as w:
                        w.execute(
                            "UPDATE sessions SET last_seen_at=? "
                            "WHERE id=?", (now_iso(), row["sid"]))
                except Exception:
                    pass
            return {"role": row["role"] or "member",
                    "mfa_enabled": bool(row["mfa_enabled"]),
                    "org_mfa_required": bool(row["org_mfa"])}

    def audit_event(self, token, action, detail=""):
        """SEC-09: audit row for mutations the core timeline does
        not cover (enterprise/platform/demo). Best-effort caller."""
        with self._connect(write=True) as conn:
            u = self._user(conn, token)
            conn.execute(
                "INSERT INTO audit (organisation_id, user_id, "
                "actor_name, actor_email, action, detail, event_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (u["organisation_id"], u["id"], u["name"],
                 u["email"], action[:100], detail[:300], now_iso()))
            return {"ok": True}

    @staticmethod
    def _user(conn, token):
        row = conn.execute(
            "SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id "
            "WHERE s.token_hash = ? AND s.expires_at > ?",
            (_token_hash(token), now_iso())).fetchone()
        if row is None:  # unknown or expired: same answer either way
            raise StoreError("Not signed in. Sign in again.", status=401)
        return dict(row)

    def logout(self, token):
        with self._connect(write=True) as conn:
            u = self._user(conn, token)
            conn.execute("DELETE FROM sessions WHERE token_hash = ?",
                         (_token_hash(token),))
            return {"ok": True, "user_id": u["id"]}

    def change_password(self, token, current_password, new_password, mfa_code=None):
        """Verify current, rehash, revoke ALL other sessions, rotate
        this one. Returns a fresh token."""
        with self._connect(write=True) as conn:
            u = self._user(conn, token)
            if not hmac.compare_digest(
                    _hash_password(current_password, u["password_salt"],
                                   u["password_iterations"])[1],
                    u["password_hash"]):
                raise StoreError("Current password is incorrect.", status=401)
            if u.get("mfa_enabled") and not self._check_mfa_code(
                    conn, u, mfa_code or ""):
                raise StoreError("Enter a valid MFA code to change "
                                 "your password.", status=401)
            salt, digest = _hash_password(new_password)
            conn.execute(
                "UPDATE users SET password_salt=?, password_hash=?, "
                "password_iterations=? WHERE id=?",
                (salt, digest, PBKDF2_ITERATIONS, u["id"]))
            conn.execute("DELETE FROM sessions WHERE user_id=?", (u["id"],))
            return {"token": self._new_session(conn, u["id"]),
                    "note": "Password changed; all other sessions revoked."}

    def revoke_all_sessions(self, token):
        with self._connect(write=True) as conn:
            u = self._user(conn, token)
            conn.execute("DELETE FROM sessions WHERE user_id=?", (u["id"],))
            return {"revoked": True,
                    "note": "All sessions revoked; sign in again."}

    def me(self, token):
        with self._connect() as conn:
            u = self._user(conn, token)
            return {"user": self._public_user(u),
                    "organisation": self._org(conn, u["organisation_id"])}

    # ---------------- reads ----------------

    @staticmethod
    def _memories(conn, org_id):
        return [_memory_from_row(r) for r in conn.execute(
            "SELECT * FROM incident_memories WHERE organisation_id = ? "
            "ORDER BY id", (org_id,))]

    def bootstrap(self, token):
        with self._connect() as conn:
            u = self._user(conn, token)
            oid = u["organisation_id"]

            def rows(table, order="id"):
                return [dict(r) for r in conn.execute(
                    f"SELECT * FROM {table} WHERE organisation_id = ? "
                    f"ORDER BY {order}", (oid,))]

            incidents = [normalise_incident(i) for i in rows("incidents")]
            org = self._org(conn, oid)
            unread = conn.execute(
                "SELECT COUNT(*) FROM notifications WHERE "
                "organisation_id=? AND user_id=? AND is_read=0",
                (oid, u["id"])).fetchone()[0]
            notifications = [self._notification_row(r) for r in conn.execute(
                "SELECT * FROM notifications WHERE organisation_id=? "
                "AND user_id=? ORDER BY id DESC LIMIT 20", (oid, u["id"]))]
            outbox_pending = conn.execute(
                "SELECT COUNT(*) FROM outbox WHERE organisation_id=? "
                "AND status='pending'", (oid,)).fetchone()[0]
            return {"user": self._public_user(u),
                    "organisation": org,
                    "org_settings": {
                        "mfa_required": org["mfa_required"],
                        "retention_days": org["retention_days"]},
                    "memories": self._memories(conn, oid),
                    "incidents": incidents,
                    "notes": rows("notes"),
                    "actions": [_normalise_action(a) for a in rows("actions")],
                    "timeline": rows("timeline", "id DESC"),
                    "notifications_unread": unread,
                    "notifications": notifications,
                    "intelligence_summary": {
                        "sla": self._sla_counts(incidents),
                        "outbox_pending": outbox_pending}}

    # ---------------- writes ----------------

    @staticmethod
    def _incident(conn, org_id, incident_id):
        iid = _canonical_id(incident_id)
        row = conn.execute(
            "SELECT * FROM incidents WHERE id = ? AND organisation_id = ?",
            (iid, org_id)).fetchone()
        if row is None:  # 404, not 403: never leak another org's record exists
            raise StoreError("Incident not found in your organisation.", status=404)
        return dict(row)

    @staticmethod
    def _add_timeline(conn, user, event):
        """Timeline + audit row in the caller's transaction."""
        oid = user["organisation_id"]
        row_id = conn.execute(
            "INSERT INTO timeline (organisation_id, user_id, actor_name, "
            "actor_email, kind, incident_id, title, detail, event_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (oid, user["id"], user["name"], user["email"], event["kind"],
             event.get("incident_id"), event["title"], event.get("detail"),
             event.get("event_at") or now_iso())).lastrowid
        conn.execute(
            "INSERT INTO audit (organisation_id, user_id, actor_name, "
            "actor_email, action, detail, event_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (oid, user["id"], user["name"], user["email"], event.get("kind", ""),
             event.get("title", ""), event.get("event_at") or now_iso()))
        return dict(conn.execute("SELECT * FROM timeline WHERE id = ?",
                                 (row_id,)).fetchone())

    @staticmethod
    def _touch_incident(conn, incident_id, when):
        conn.execute("UPDATE incidents SET updated_at_text = ? WHERE id = ?",
                     (when, incident_id))
        return dict(conn.execute("SELECT * FROM incidents WHERE id = ?",
                                 (incident_id,)).fetchone())

    def create_incident(self, token, incident, timeline):
        with self._connect(write=True) as conn:
            u = self._user(conn, token)
            oid = u["organisation_id"]
            memories = self._memories(conn, oid)
            crid = incident.get("client_request_id")
            if crid:  # idempotency, scoped to the organisation
                existing = conn.execute(
                    "SELECT * FROM incidents WHERE organisation_id = ? "
                    "AND client_request_id = ?", (oid, crid)).fetchone()
                if existing:
                    if (existing["payload_hash"] and incident.get("payload_hash")
                            and existing["payload_hash"]
                            != incident["payload_hash"]):
                        raise StoreError(
                            "client_request_id was already used with a "
                            "different incident payload; use a new "
                            "client_request_id for a different incident.",
                            status=409)
                    return {"incident": normalise_incident(existing),
                            "timeline_event": None, "organisation_id": oid,
                            "memories": memories, "duplicate": True}
            now = incident.get("created_at_text") or now_iso()
            iid = conn.execute(
                "INSERT INTO incidents (organisation_id, created_by, "
                "created_by_name, created_by_email, scenario_id, arc, service, "
                "title, symptoms, description, environment, severity, "
                "occurred_at, client_request_id, payload_hash, "
                "recent_change, logs_json, "
                "status, created_at_text, updated_at_text, priority, "
                "workflow_stage, sla_due_at, source, fingerprint) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, "
                "?, ?, ?, ?, ?, ?, ?, ?)",
                (oid, u["id"], u["name"], u["email"],
                 incident.get("scenario_id"), incident.get("arc"),
                 incident["service"], incident["title"],
                 incident.get("symptoms", ""), incident.get("description", ""),
                 incident.get("environment", "unspecified"),
                 incident.get("severity", "unspecified"),
                 incident.get("occurred_at"), crid,
                 incident.get("payload_hash"),
                 incident.get("recent_change", ""),
                 json.dumps(incident.get("logs") or []),
                 incident.get("status", "open"), now,
                 incident.get("updated_at_text") or now,
                 incident.get("priority")
                 or priority_for(incident.get("severity")),
                 incident.get("workflow_stage") or "new",
                 incident.get("sla_due_at")
                 or sla_due_for(now, incident.get("severity")),
                 incident.get("source") or "manual",
                 incident.get("fingerprint"))).lastrowid
            event = self._add_timeline(conn, u, {**timeline, "incident_id": iid})
            self._notify(conn, oid, None, "incident_created",
                         f"Incident created: {incident['title']}",
                         incident["service"], iid, exclude_user_id=u["id"])
            row = dict(conn.execute("SELECT * FROM incidents WHERE id = ?",
                                    (iid,)).fetchone())
            return {"incident": normalise_incident(row), "timeline_event": event,
                    "organisation_id": oid, "memories": memories,
                    "duplicate": False}

    def add_note(self, token, incident_id, note):
        with self._connect(write=True) as conn:
            u = self._user(conn, token)
            inc = self._incident(conn, u["organisation_id"], incident_id)
            now = note.get("created_at_text") or now_iso()
            nid = conn.execute(
                "INSERT INTO notes (organisation_id, incident_id, created_by, "
                "created_by_name, created_by_email, note, created_at_text) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (u["organisation_id"], inc["id"], u["id"], u["name"],
                 u["email"], note["note"], now)).lastrowid
            inc = self._touch_incident(conn, inc["id"], now)
            event = self._add_timeline(conn, u, {
                "kind": "note", "incident_id": inc["id"],
                "title": f"Investigation note on {inc['title']}",
                "detail": note["note"][:300], "event_at": now})
            return {"note": dict(conn.execute("SELECT * FROM notes WHERE id = ?",
                                              (nid,)).fetchone()),
                    "incident": normalise_incident(inc),
                    "timeline_event": event,
                    "organisation_id": u["organisation_id"]}

    def add_action(self, token, incident_id, action):
        with self._connect(write=True) as conn:
            u = self._user(conn, token)
            inc = self._incident(conn, u["organisation_id"], incident_id)
            now = action.get("created_at_text") or now_iso()
            attempted = action["state"] == "attempted"
            aid = conn.execute(
                "INSERT INTO actions (organisation_id, incident_id, created_by, "
                "created_by_name, created_by_email, action_text, state, source, "
                "dangerous, attempted_by_name, attempted_by_email, attempted_at, "
                "created_at_text, updated_at_text) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (u["organisation_id"], inc["id"], u["id"], u["name"], u["email"],
                 action["action_text"], action["state"], action.get("source"),
                 int(bool(action.get("dangerous"))),
                 u["name"] if attempted else None,
                 u["email"] if attempted else None,
                 now if attempted else None, now, now)).lastrowid
            inc = self._touch_incident(conn, inc["id"], now)
            event = self._add_timeline(conn, u, {
                "kind": f"action_{action['state']}", "incident_id": inc["id"],
                "title": f"{label_for(action['state'])}: {inc['title']}",
                "detail": action["action_text"][:300], "event_at": now})
            return {"action": _normalise_action(conn.execute(
                        "SELECT * FROM actions WHERE id = ?", (aid,)).fetchone()),
                    "incident": normalise_incident(inc),
                    "timeline_event": event,
                    "organisation_id": u["organisation_id"]}

    @staticmethod
    def _action(conn, org_id, incident_id, action_id):
        aid = _canonical_id(action_id)
        row = conn.execute(
            "SELECT * FROM actions WHERE id = ? AND incident_id = ? "
            "AND organisation_id = ?", (aid, incident_id, org_id)).fetchone()
        if row is None:
            raise StoreError("Action not found on this incident.", status=404)
        return dict(row)

    def attempt_action(self, token, incident_id, action_id, body):
        with self._connect(write=True) as conn:
            u = self._user(conn, token)
            inc = self._incident(conn, u["organisation_id"], incident_id)
            action = self._action(conn, u["organisation_id"], inc["id"], action_id)
            if action["state"] != "suggested":
                raise StoreError(f"Only a Suggested action can be marked Attempted "
                                 f"(this one is {label_for(action['state'])}).",
                                 status=409)
            if action.get("dangerous") and not body.get("human_approved"):
                raise StoreError("This action was flagged dangerous; explicit "
                                 "human approval is required to record an attempt.",
                                 status=400)
            now = body.get("attempted_at") or now_iso()
            conn.execute(
                "UPDATE actions SET state = 'attempted', attempted_by_name = ?, "
                "attempted_by_email = ?, attempted_at = ?, updated_at_text = ? "
                "WHERE id = ?", (u["name"], u["email"], now, now, action["id"]))
            inc = self._touch_incident(conn, inc["id"], now)
            event = self._add_timeline(conn, u, {
                "kind": "action_attempted", "incident_id": inc["id"],
                "title": f"Attempted: {inc['title']}",
                "detail": action["action_text"][:300], "event_at": now})
            return {"action": _normalise_action(conn.execute(
                        "SELECT * FROM actions WHERE id = ?",
                        (action["id"],)).fetchone()),
                    "incident": normalise_incident(inc),
                    "timeline_event": event,
                    "organisation_id": u["organisation_id"]}

    @staticmethod
    def _insert_memory(conn, org_id, memory_key, fields):
        cols = ["organisation_id", "memory_key", *MEMORY_FIELDS,
                "payload_hash"]
        values = [org_id, memory_key] + [
            int(bool(fields.get(k))) if k == "simulated" else fields.get(k)
            for k in MEMORY_FIELDS] + [fields.get("payload_hash")]
        conn.execute(
            f"INSERT INTO incident_memories ({', '.join(cols)}) "
            f"VALUES ({', '.join('?' * len(cols))})", values)

    def record_outcome(self, token, incident_id, o):
        """One transaction: ownership check, optional action transition
        (attempted only), memory built from the STORED incident (never
        client-supplied incident fields), incident status + timeline +
        audit. Confirmation itself (engineer_confirmed, evidence for
        verified) is enforced in main.py before this runs."""
        with self._connect(write=True) as conn:
            u = self._user(conn, token)
            oid = u["organisation_id"]
            inc = self._incident(conn, oid, incident_id)
            crid = o.get("client_request_id")
            if crid:  # idempotency, scoped to organisation + incident
                existing = conn.execute(
                    "SELECT * FROM incident_memories WHERE organisation_id = ? "
                    "AND source_incident_id = ? AND client_request_id = ?",
                    (oid, inc["id"], crid)).fetchone()
                if existing:
                    if (existing["payload_hash"] and o.get("payload_hash")
                            and existing["payload_hash"] != o["payload_hash"]):
                        raise StoreError(
                            "client_request_id was already used with a "
                            "different outcome payload; use a new "
                            "client_request_id for a different outcome.",
                            status=409)
                    action = conn.execute(
                        "SELECT * FROM actions WHERE memory_key = ? "
                        "AND organisation_id = ?",
                        (existing["memory_key"], oid)).fetchone()
                    return {"memory": _memory_from_row(existing),
                            "incident": normalise_incident(inc),
                            "action": _normalise_action(action) if action else None,
                            "timeline_event": None, "organisation_id": oid,
                            "duplicate": True}
            if inc.get("status") == "resolved" and not o.get("reopen"):
                raise StoreError(
                    "This incident is resolved. Recording another outcome "
                    "reopens it; resend with reopen=true to confirm that "
                    "is intended.", status=409)
            state = o.get("outcome_state") or state_for_raw(o["outcome"])
            action = None
            if o.get("action_id") is not None:
                action = self._action(conn, oid, inc["id"], o["action_id"])
                if action["state"] != "attempted":
                    raise StoreError(
                        f"A confirmed outcome can only be recorded for an Attempted "
                        f"action (this one is {label_for(action['state'])}). Record "
                        "the attempt first; nothing is auto-converted.", status=409)
            now = o.get("confirmed_at") or o["occurred_at"]
            self._insert_memory(conn, oid, o["memory_key"], {
                "arc": inc.get("arc") or f"custom-{inc['id']}",
                "service": inc["service"], "title": inc["title"],
                "symptoms": inc["symptoms"],
                "recent_change": inc.get("recent_change", ""),
                "fix_attempted": o["fix_attempted"], "outcome": o["outcome"],
                "outcome_state": state,
                "environment": inc.get("environment", "unspecified"),
                "evidence": o.get("evidence", ""),
                "confirmed_by_name": u["name"], "confirmed_by_email": u["email"],
                "confirmed_at": now, "client_request_id": crid,
                "source_incident_id": inc["id"],
                "recurrence": o.get("recurrence", ""),
                "root_cause": o.get("root_cause", ""),
                "recommended_fix": (o["fix_attempted"]
                                    if state == "verified_successful" else ""),
                "first_check": "Verify against the remembered evidence first",
                "severity": inc.get("severity") or "unspecified",
                "occurred_at": o["occurred_at"],
                "simulated": (inc.get("scenario_id") != "custom"
                              or inc.get("environment") == "simulated"),
                "source": "live-outcome",
                "payload_hash": o.get("payload_hash")})
            if action is None:  # direct confirmed form: engineer attests attempt+result
                aid = conn.execute(
                    "INSERT INTO actions (organisation_id, incident_id, "
                    "created_by, created_by_name, created_by_email, action_text, "
                    "state, source, dangerous, attempted_by_name, "
                    "attempted_by_email, attempted_at, created_at_text) "
                    "VALUES (?, ?, ?, ?, ?, ?, 'attempted', 'engineer', ?, ?, ?, ?, ?)",
                    (oid, inc["id"], u["id"], u["name"], u["email"],
                     o["fix_attempted"], int(bool(o.get("dangerous"))),
                     u["name"], u["email"], now, now)).lastrowid
                action = {"id": aid}
            conn.execute(
                "UPDATE actions SET state = ?, confirmed_by_name = ?, "
                "confirmed_by_email = ?, confirmed_at = ?, evidence = ?, "
                "memory_key = ?, updated_at_text = ? WHERE id = ?",
                (state, u["name"], u["email"], now, o.get("evidence", ""),
                 o["memory_key"], now, action["id"]))
            conn.execute(
                "UPDATE incidents SET status = ?, updated_at_text = ?, "
                "workflow_stage = CASE WHEN ?='verified_successful' "
                "THEN 'mitigated' ELSE workflow_stage END WHERE id = ?",
                ("resolved" if state == "verified_successful" else "open",
                 now, state, inc["id"]))
            inc = dict(conn.execute("SELECT * FROM incidents WHERE id = ?",
                                    (inc["id"],)).fetchone())
            event = self._add_timeline(conn, u, {
                "kind": o["timeline_kind"], "incident_id": inc["id"],
                "title": f"Outcome retained for {inc['title']}",
                "detail": o["timeline_detail"], "event_at": o["occurred_at"]})
            memory = conn.execute(
                "SELECT * FROM incident_memories WHERE organisation_id = ? "
                "AND memory_key = ?", (oid, o["memory_key"])).fetchone()
            return {"memory": _memory_from_row(memory),
                    "incident": normalise_incident(inc),
                    "action": _normalise_action(conn.execute(
                        "SELECT * FROM actions WHERE id = ?",
                        (action["id"],)).fetchone()),
                    "timeline_event": event, "organisation_id": oid,
                    "duplicate": False}

    # ---------------- schema / backup / ML metadata ----------------

    def schema_info(self):
        with self._connect() as conn:
            tables = [r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name NOT LIKE 'sqlite_%' ORDER BY name")]
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
            fk = conn.execute("PRAGMA foreign_key_check").fetchall()
            return {"schema_version": version, "tables": tables,
                    "table_count": len(tables), "integrity": integrity,
                    "foreign_key_violations": len(fk),
                    "journal_mode": conn.execute(
                        "PRAGMA journal_mode").fetchone()[0]}

    def backup_to(self, destination, force=False):
        """Consistent online backup via SQLite backup API. Refuses to
        overwrite the live file or an existing destination (unless
        force), verifies the copy, and chmods it 0600 (it contains
        password and session-token hashes)."""
        if not self.path.exists():
            raise StoreError("No live database file exists yet; nothing "
                             "to back up.", status=400)
        dest = Path(destination).expanduser()
        if not dest.is_absolute():
            dest = _REPO_ROOT / dest
        if dest.resolve() == self.path.resolve() or (
                dest.exists() and os.path.samefile(dest, self.path)):
            raise StoreError("Backup destination must differ from the live "
                             "database file.", status=400)
        if dest.exists() and not force:
            raise StoreError("Backup destination already exists; choose a "
                             "new name or pass force to overwrite it.",
                             status=409)
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            # Create owner-only BEFORE any data is written (no window).
            fd = os.open(dest, os.O_CREAT | os.O_WRONLY, 0o600)
            os.close(fd)
            os.chmod(dest, 0o600)
        except OSError as e:
            raise _db_error(e) from e
        try:
            src = sqlite3.connect(self.path, timeout=5.0)
            try:
                dst = sqlite3.connect(dest)
                try:
                    src.backup(dst)
                finally:
                    dst.close()
            finally:
                src.close()
        except (sqlite3.Error, OSError) as e:
            raise _db_error(e) from e
        try:
            os.chmod(dest, 0o600)
            from urllib.parse import quote as _q
            check = sqlite3.connect(
                f"file:{_q(str(dest))}?mode=ro", uri=True)
            try:
                integrity = check.execute(
                    "PRAGMA integrity_check").fetchone()[0]
            finally:
                check.close()
        except (sqlite3.Error, OSError) as e:
            raise _db_error(e) from e
        if integrity != "ok":
            raise StoreError("Backup copy failed its integrity check; "
                             "do not rely on it.", status=503)
        return {"backup_path": str(dest), "bytes": dest.stat().st_size,
                "integrity": integrity}

    def save_ml_model(self, model_key, version, algorithm, artifact,
                      metrics, training_examples, vocabulary_size,
                      categories, data_note=""):
        with self._connect(write=True) as conn:
            conn.execute(
                "INSERT INTO ml_models (model_key, version, algorithm, "
                "trained_at, training_examples, vocabulary_size, "
                "categories_json, metrics_json, artifact_json, data_note) "
                "VALUES (?,?,?,?,?,?,?,?,?,?)",
                (model_key, version, algorithm, now_iso(), training_examples,
                 vocabulary_size, json.dumps(categories), json.dumps(metrics),
                 json.dumps(artifact), data_note))
            row = conn.execute(
                "SELECT * FROM ml_models WHERE id = last_insert_rowid()"
            ).fetchone()
            return self._ml_model_row(row, include_artifact=False)

    @staticmethod
    def _ml_model_row(row, include_artifact=True):
        out = dict(row)
        try:
            out["categories"] = json.loads(out.pop("categories_json") or "[]")
            out["metrics"] = json.loads(out.pop("metrics_json") or "{}")
            artifact = json.loads(out.pop("artifact_json") or "{}")
        except ValueError as e:
            raise StoreError("Stored ML model record is corrupt; retrain "
                             "with scripts/retrain_pattern_model.py.",
                             status=503) from e
        if include_artifact:
            out["artifact"] = artifact
        return out

    def latest_ml_model(self, include_artifact=True):
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM ml_models ORDER BY id DESC LIMIT 1").fetchone()
            return self._ml_model_row(row, include_artifact) if row else None

    def record_ml_evaluation(self, model_id, metrics):
        with self._connect(write=True) as conn:
            eid = conn.execute(
                "INSERT INTO ml_evaluations (model_id, evaluated_at, "
                "evaluation_examples, accuracy, top3_accuracy, "
                "ood_rejection_rate, max_train_eval_similarity, "
                "max_train_seed_similarity, metrics_json) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (model_id, now_iso(), metrics.get("evaluation_examples", 0),
                 metrics.get("accuracy"), metrics.get("top3_accuracy"),
                 metrics.get("ood_rejection_rate",
                             (metrics.get("ood") or {}).get("rejection_rate")),
                 metrics.get("max_train_eval_similarity"),
                 metrics.get("max_train_seed_similarity"),
                 json.dumps(metrics))).lastrowid
            return {"id": eid, "model_id": model_id, "metrics": metrics}

    def record_ml_prediction(self, token, incident_id, model_id, prediction):
        with self._connect(write=True) as conn:
            u = self._user(conn, token)
            inc = self._incident(conn, u["organisation_id"], incident_id)
            pid = conn.execute(
                "INSERT INTO ml_predictions (organisation_id, incident_id, "
                "model_id, predicted_pattern, confidence, ood, "
                "temporary_fix_risk, top3_json, supporting_signals_json, "
                "created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (u["organisation_id"], inc["id"], model_id,
                 prediction.get("pattern"), prediction.get("confidence"),
                 int(bool(prediction.get("ood"))),
                 (prediction.get("temporary_fix_risk") or {}).get("level")
                 if isinstance(prediction.get("temporary_fix_risk"), dict)
                 else prediction.get("temporary_fix_risk"),
                 json.dumps(prediction.get("top3") or []),
                 json.dumps(prediction.get("supporting_signals") or []),
                 now_iso())).lastrowid
            return {"id": pid, "incident_id": inc["id"]}

    def list_incidents_page(self, token, limit=50, offset=0, status=None,
                            q=None, service=None, severity=None,
                            workflow_stage=None, assignee_email=None):
        if not (1 <= int(limit) <= 200) or int(offset) < 0:
            raise StoreError("limit must be 1-200 and offset >= 0.",
                             status=422)
        if status not in (None, "open", "resolved"):
            raise StoreError("status must be open or resolved.", status=422)
        if workflow_stage is not None and workflow_stage not in WORKFLOW_STAGES:
            raise StoreError("workflow_stage is not a known stage.",
                             status=422)
        limit = int(limit); offset = int(offset)
        with self._connect() as conn:
            u = self._user(conn, token); oid = u["organisation_id"]
            where = "organisation_id = ?"; args = [oid]
            if status:
                where += " AND status = ?"; args.append(status)
            if service:
                where += " AND lower(service) = lower(?)"; args.append(service)
            if severity:
                where += " AND severity = ?"; args.append(severity)
            if workflow_stage:
                where += " AND workflow_stage = ?"; args.append(workflow_stage)
            if assignee_email:
                where += " AND lower(assignee_email) = lower(?)"
                args.append(assignee_email)
            if q:
                like = "%" + q.replace("\\", "\\\\").replace(
                    "%", "\\%").replace("_", "\\_") + "%"
                where += (" AND (title LIKE ? ESCAPE '\\' OR service LIKE ? "
                          "ESCAPE '\\' OR symptoms LIKE ? ESCAPE '\\' OR "
                          "description LIKE ? ESCAPE '\\')")
                args += [like] * 4
            total = conn.execute(
                f"SELECT count(*) FROM incidents WHERE {where}", args).fetchone()[0]
            rows = conn.execute(
                f"SELECT * FROM incidents WHERE {where} ORDER BY id DESC "
                "LIMIT ? OFFSET ?", (*args, limit, offset))
            return {"items": [normalise_incident(r) for r in rows],
                    "total": total, "limit": limit, "offset": offset,
                    "has_more": offset + limit < total}

    def list_memories_page(self, token, limit=50, offset=0):
        if not (1 <= int(limit) <= 200) or int(offset) < 0:
            raise StoreError("limit must be 1-200 and offset >= 0.",
                             status=422)
        limit = int(limit); offset = int(offset)
        with self._connect() as conn:
            u = self._user(conn, token); oid = u["organisation_id"]
            total = conn.execute(
                "SELECT count(*) FROM incident_memories WHERE organisation_id=?",
                (oid,)).fetchone()[0]
            rows = conn.execute(
                "SELECT * FROM incident_memories WHERE organisation_id=? "
                "ORDER BY id LIMIT ? OFFSET ?", (oid, limit, offset))
            return {"items": [_memory_from_row(r) for r in rows],
                    "total": total, "limit": limit, "offset": offset,
                    "has_more": offset + limit < total}


    def bulk_seed(self, token, memories):
        """Idempotent: an existing memory_key in this organisation is skipped."""
        with self._connect(write=True) as conn:
            u = self._user(conn, token)
            oid = u["organisation_id"]
            existing = {r[0] for r in conn.execute(
                "SELECT memory_key FROM incident_memories "
                "WHERE organisation_id = ?", (oid,))}
            created = 0
            for m in memories:
                if m["id"] in existing:
                    continue
                self._insert_memory(conn, oid, m["id"], m)
                existing.add(m["id"])
                created += 1
            return {"created": created, "skipped": len(memories) - created}

    # ---------------- advanced operations (schema v5) ----------------

    @staticmethod
    def _require_role(user, roles):
        if (user.get("role") or "member") not in roles:
            raise StoreError(
                "This action requires the " + " or ".join(roles) +
                " role in your organisation.", status=403)

    @staticmethod
    def _notification_row(row):
        out = dict(row)
        out["is_read"] = bool(out.get("is_read"))
        out["read"] = out["is_read"]
        return out

    @staticmethod
    def _sla_counts(incidents):
        open_inc = [i for i in incidents if i.get("status") != "resolved"]
        return {"open": len(open_inc),
                "breached": sum(1 for i in open_inc
                                if i["sla"]["breached"]),
                "at_risk": sum(1 for i in open_inc
                               if i["sla"]["at_risk"]
                               and not i["sla"]["breached"]),
                "ack_breached": sum(1 for i in open_inc
                                    if i["sla"]["ack_breached"])}

    @staticmethod
    def _notify(conn, org_id, user_id, kind, title, detail=None,
                incident_id=None, exclude_user_id=None):
        """user_id=None notifies every user in the organisation."""
        if user_id is not None:
            targets = [user_id]
        else:
            targets = [r[0] for r in conn.execute(
                "SELECT id FROM users WHERE organisation_id=?", (org_id,))]
        now = now_iso()
        for target in targets:
            if exclude_user_id is not None and target == exclude_user_id \
                    and user_id is None:
                continue
            conn.execute(
                "INSERT INTO notifications (organisation_id, user_id, kind, "
                "title, detail, incident_id, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (org_id, target, kind, title[:300],
                 (detail or "")[:1000] or None, incident_id, now))

    @staticmethod
    def _audit_only(conn, user, action, detail):
        conn.execute(
            "INSERT INTO audit (organisation_id, user_id, actor_name, "
            "actor_email, action, detail, event_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (user["organisation_id"], user["id"], user["name"],
             user["email"], action, detail, now_iso()))

    def assign_incident(self, token, incident_id, assignee_email):
        with self._connect(write=True) as conn:
            u = self._user(conn, token)
            oid = u["organisation_id"]
            inc = self._incident(conn, oid, incident_id)
            email = (assignee_email or "").strip().lower()
            row = conn.execute(
                "SELECT * FROM users WHERE organisation_id=? AND email=?",
                (oid, email)).fetchone()
            if row is None:
                # Same answer for unknown and other-org emails.
                raise StoreError(
                    "Assignee must be a user in your organisation.",
                    status=422)
            assignee = dict(row)
            now = now_iso()
            conn.execute(
                "UPDATE incidents SET assignee_id=?, assignee_name=?, "
                "assignee_email=?, updated_at_text=? WHERE id=?",
                (assignee["id"], assignee["name"], assignee["email"],
                 now, inc["id"]))
            event = self._add_timeline(conn, u, {
                "kind": "incident_assigned", "incident_id": inc["id"],
                "title": f"Assigned {inc['title']} to {assignee['name']}",
                "detail": assignee["email"], "event_at": now})
            self._notify(conn, oid, assignee["id"], "incident_assigned",
                         f"You were assigned: {inc['title']}",
                         inc["service"], inc["id"])
            row = dict(conn.execute("SELECT * FROM incidents WHERE id=?",
                                    (inc["id"],)).fetchone())
            return {"incident": normalise_incident(row),
                    "timeline_event": event, "organisation_id": oid}

    def set_workflow(self, token, incident_id, stage):
        if stage not in ("acknowledged", "investigating", "mitigated",
                         "escalated"):
            raise StoreError("stage must be acknowledged, investigating, "
                             "mitigated or escalated.", status=422)
        with self._connect(write=True) as conn:
            u = self._user(conn, token)
            oid = u["organisation_id"]
            inc = self._incident(conn, oid, incident_id)
            now = now_iso()
            ack = inc.get("acknowledged_at")
            if stage in ("acknowledged", "investigating", "mitigated",
                         "escalated") and not ack:
                ack = now  # first response stops the ack timer
            escalated_at = inc.get("escalated_at")
            level = int(inc.get("escalation_level") or 0)
            if stage == "escalated":
                escalated_at = now
                level += 1
            conn.execute(
                "UPDATE incidents SET workflow_stage=?, acknowledged_at=?, "
                "escalated_at=?, escalation_level=?, updated_at_text=? "
                "WHERE id=?",
                (stage, ack, escalated_at, level, now, inc["id"]))
            event = self._add_timeline(conn, u, {
                "kind": f"workflow_{stage}", "incident_id": inc["id"],
                "title": f"{inc['title']} moved to {stage}",
                "detail": (f"Escalation level {level}"
                           if stage == "escalated" else stage),
                "event_at": now})
            if stage == "escalated":
                self._notify(conn, oid, None, "incident_escalated",
                             f"Escalated: {inc['title']}",
                             f"Escalation level {level}", inc["id"],
                             exclude_user_id=u["id"])
            row = dict(conn.execute("SELECT * FROM incidents WHERE id=?",
                                    (inc["id"],)).fetchone())
            return {"incident": normalise_incident(row),
                    "timeline_event": event, "organisation_id": oid}

    # ---- notifications / saved views ----

    def list_notifications(self, token, limit=50):
        with self._connect() as conn:
            u = self._user(conn, token)
            rows = [self._notification_row(r) for r in conn.execute(
                "SELECT * FROM notifications WHERE organisation_id=? "
                "AND user_id=? ORDER BY id DESC LIMIT ?",
                (u["organisation_id"], u["id"], max(1, min(200, limit))))]
            unread = sum(1 for r in conn.execute(
                "SELECT is_read FROM notifications WHERE "
                "organisation_id=? AND user_id=? AND is_read=0",
                (u["organisation_id"], u["id"])))
            return {"items": rows, "notifications": rows,
                    "unread": unread, "notifications_unread": unread}

    def mark_notifications_read(self, token, ids=None, all_read=False):
        with self._connect(write=True) as conn:
            u = self._user(conn, token)
            now = now_iso()
            if all_read:
                cur = conn.execute(
                    "UPDATE notifications SET is_read=1, read_at=? WHERE "
                    "organisation_id=? AND user_id=? AND is_read=0",
                    (now, u["organisation_id"], u["id"]))
            else:
                clean = [_canonical_id(i) for i in (ids or [])]
                clean = [i for i in clean if i > 0]
                if not clean:
                    raise StoreError("Provide ids or all=true.",
                                     status=422)
                marks = ",".join("?" * len(clean))
                cur = conn.execute(
                    f"UPDATE notifications SET is_read=1, read_at=? WHERE "
                    f"organisation_id=? AND user_id=? AND id IN ({marks})",
                    (now, u["organisation_id"], u["id"], *clean))
            unread = conn.execute(
                "SELECT COUNT(*) FROM notifications WHERE "
                "organisation_id=? AND user_id=? AND is_read=0",
                (u["organisation_id"], u["id"])).fetchone()[0]
            return {"updated": cur.rowcount, "unread": unread,
                    "notifications_unread": unread}

    def list_saved_views(self, token):
        with self._connect() as conn:
            u = self._user(conn, token)
            items = []
            for r in conn.execute(
                    "SELECT * FROM saved_views WHERE organisation_id=? "
                    "AND user_id=? ORDER BY name",
                    (u["organisation_id"], u["id"])):
                out = dict(r)
                try:
                    out["filters"] = json.loads(out.pop("filters_json")
                                                or "{}")
                except ValueError:
                    out["filters"] = {}
                items.append(out)
            return {"items": items, "saved_views": items}

    def create_saved_view(self, token, name, filters):
        with self._connect(write=True) as conn:
            u = self._user(conn, token)
            now = now_iso()
            conn.execute(
                "INSERT INTO saved_views (organisation_id, user_id, name, "
                "filters_json, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(organisation_id, user_id, name) DO UPDATE SET "
                "filters_json=excluded.filters_json, "
                "updated_at=excluded.updated_at",
                (u["organisation_id"], u["id"], name,
                 json.dumps(filters or {}), now, now))
            row = conn.execute(
                "SELECT * FROM saved_views WHERE organisation_id=? AND "
                "user_id=? AND name=?",
                (u["organisation_id"], u["id"], name)).fetchone()
            out = dict(row)
            out["filters"] = json.loads(out.pop("filters_json") or "{}")
            return {"saved_view": out, **out}

    def delete_saved_view(self, token, view_id):
        with self._connect(write=True) as conn:
            u = self._user(conn, token)
            cur = conn.execute(
                "DELETE FROM saved_views WHERE id=? AND organisation_id=? "
                "AND user_id=?",
                (_canonical_id(view_id), u["organisation_id"], u["id"]))
            if cur.rowcount == 0:
                raise StoreError("Saved view not found.", status=404)
            return {"deleted": True, "id": _canonical_id(view_id)}

    # ---- dependencies ----

    def list_dependencies(self, token):
        with self._connect() as conn:
            u = self._user(conn, token)
            items = [dict(r) for r in conn.execute(
                "SELECT * FROM service_dependencies WHERE "
                "organisation_id=? ORDER BY service, depends_on",
                (u["organisation_id"],))]
            return {"items": items, "dependencies": items}

    def create_dependency(self, token, service, depends_on, criticality,
                          note):
        if service.strip().lower() == depends_on.strip().lower():
            raise StoreError("A service cannot depend on itself.",
                             status=422)
        with self._connect(write=True) as conn:
            u = self._user(conn, token)
            try:
                did = conn.execute(
                    "INSERT INTO service_dependencies (organisation_id, "
                    "service, depends_on, criticality, note, created_by, "
                    "created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (u["organisation_id"], service, depends_on,
                     criticality, note, u["id"], now_iso())).lastrowid
            except sqlite3.IntegrityError:
                raise StoreError("That dependency already exists.",
                                 status=409)
            row = dict(conn.execute(
                "SELECT * FROM service_dependencies WHERE id=?",
                (did,)).fetchone())
            self._audit_only(conn, u, "dependency_created",
                             f"{service} depends on {depends_on}")
            return {"dependency": row, **row}

    def delete_dependency(self, token, dep_id):
        with self._connect(write=True) as conn:
            u = self._user(conn, token)
            cur = conn.execute(
                "DELETE FROM service_dependencies WHERE id=? AND "
                "organisation_id=?",
                (_canonical_id(dep_id), u["organisation_id"]))
            if cur.rowcount == 0:
                raise StoreError("Dependency not found in your "
                                 "organisation.", status=404)
            self._audit_only(conn, u, "dependency_deleted",
                             f"dependency {_canonical_id(dep_id)}")
            return {"deleted": True, "id": _canonical_id(dep_id)}

    # ---- sessions ----

    def list_sessions(self, token):
        with self._connect() as conn:
            u = self._user(conn, token)
            current = _token_hash(token)
            items = []
            for r in conn.execute(
                    "SELECT * FROM sessions WHERE user_id=? AND "
                    "expires_at>? ORDER BY id DESC", (u["id"], now_iso())):
                items.append({
                    "id": r["id"], "created_at": r["created_at"],
                    "expires_at": r["expires_at"],
                    "user_agent": r["user_agent"],
                    "last_seen_at": r["last_seen_at"] or r["created_at"],
                    "current": hmac.compare_digest(r["token_hash"],
                                                   current)})
            return {"items": items, "sessions": items}

    def revoke_session(self, token, session_id):
        with self._connect(write=True) as conn:
            u = self._user(conn, token)
            cur = conn.execute(
                "DELETE FROM sessions WHERE id=? AND user_id=?",
                (_canonical_id(session_id), u["id"]))
            if cur.rowcount == 0:
                raise StoreError("Session not found.", status=404)
            return {"revoked": True, "id": _canonical_id(session_id)}

    # ---- org settings / retention / audit / exports ----

    def org_settings(self, token):
        with self._connect() as conn:
            u = self._user(conn, token)
            org = self._org(conn, u["organisation_id"])
            return {"organisation_id": org["id"],
                    "mfa_required": org["mfa_required"],
                    "retention_days": org["retention_days"],
                    "role": u.get("role")}

    def update_org_settings(self, token, mfa_required=None,
                            retention_days=None):
        with self._connect(write=True) as conn:
            u = self._user(conn, token)
            self._require_role(u, ("owner",))
            org = self._org(conn, u["organisation_id"])
            new_mfa = org["mfa_required"] if mfa_required is None \
                else bool(mfa_required)
            new_ret = org["retention_days"] if retention_days is None \
                else int(retention_days)
            if not (1 <= new_ret <= 3650):
                raise StoreError("retention_days must be 1-3650.",
                                 status=422)
            conn.execute(
                "UPDATE organisations SET mfa_required=?, "
                "retention_days=? WHERE id=?",
                (int(new_mfa), new_ret, u["organisation_id"]))
            self._audit_only(
                conn, u, "org_settings_updated",
                f"mfa_required={new_mfa} retention_days={new_ret}")
            return {"organisation_id": u["organisation_id"],
                    "mfa_required": new_mfa, "retention_days": new_ret,
                    "note": ("Members without MFA are restricted to "
                             "MFA enrolment (and logout) until they "
                             "enrol." if new_mfa else None)}

    def retention_purge(self, token, dry_run=True, confirm=False):
        with self._connect(write=True) as conn:
            u = self._user(conn, token)
            self._require_role(u, ("owner",))
            org = self._org(conn, u["organisation_id"])
            days = org["retention_days"]
            cutoff = fmt_iso(datetime.now(timezone.utc)
                             - timedelta(days=days))
            oid = u["organisation_id"]
            inc_ids = [r[0] for r in conn.execute(
                "SELECT id FROM incidents WHERE organisation_id=? AND "
                "status='resolved' AND created_at_text<?", (oid, cutoff))]
            mem_ids = [r[0] for r in conn.execute(
                "SELECT id FROM incident_memories WHERE "
                "organisation_id=? AND COALESCE(confirmed_at, occurred_at)"
                "<?", (oid, cutoff))]
            # Memories tied to purged incidents go with them.
            if inc_ids:
                marks = ",".join("?" * len(inc_ids))
                tied = [r[0] for r in conn.execute(
                    f"SELECT id FROM incident_memories WHERE "
                    f"organisation_id=? AND source_incident_id IN ({marks})",
                    (oid, *inc_ids))]
                mem_ids = sorted(set(mem_ids) | set(tied))
            counts = {"incidents": len(inc_ids), "memories": len(mem_ids)}
            if dry_run:
                return {"dry_run": True, "retention_days": days,
                        "cutoff": cutoff, "would_delete": counts,
                        **counts}
            if not confirm:
                raise StoreError(
                    "Set confirm=true to actually purge; nothing was "
                    "deleted.", status=400)
            if mem_ids:
                marks = ",".join("?" * len(mem_ids))
                conn.execute(
                    f"DELETE FROM incident_memories WHERE id IN ({marks})",
                    mem_ids)
            if inc_ids:
                marks = ",".join("?" * len(inc_ids))
                for table in ("notes", "actions", "alert_events",
                              "postmortems", "ml_predictions",
                              "notifications"):
                    conn.execute(
                        f"DELETE FROM {table} WHERE incident_id IN "
                        f"({marks})", inc_ids)
                conn.execute(
                    f"UPDATE runbook_runs SET incident_id=NULL WHERE "
                    f"incident_id IN ({marks})", inc_ids)
                conn.execute(
                    f"UPDATE timeline SET incident_id=NULL WHERE "
                    f"incident_id IN ({marks})", inc_ids)
                conn.execute(
                    f"DELETE FROM incidents WHERE id IN ({marks})", inc_ids)
            self._audit_only(conn, u, "retention_purge",
                             f"deleted incidents={counts['incidents']} "
                             f"memories={counts['memories']} "
                             f"retention_days={days}")
            return {"dry_run": False, "retention_days": days,
                    "cutoff": cutoff, "deleted": counts, **counts}

    def list_audit(self, token, limit=100):
        with self._connect() as conn:
            u = self._user(conn, token)
            self._require_role(u, ("owner", "admin"))
            items = [dict(r) for r in conn.execute(
                "SELECT * FROM audit WHERE organisation_id=? "
                "ORDER BY id DESC LIMIT ?",
                (u["organisation_id"], max(1, min(1000, limit))))]
            return {"items": items, "audit": items, "total": len(items)}

    def export_rows(self, token, kind):
        with self._connect() as conn:
            u = self._user(conn, token)
            oid = u["organisation_id"]
            if kind == "audit":
                self._require_role(u, ("owner", "admin"))
                return [dict(r) for r in conn.execute(
                    "SELECT * FROM audit WHERE organisation_id=? "
                    "ORDER BY id LIMIT 5001", (oid,))]
            return [normalise_incident(r) for r in conn.execute(
                "SELECT * FROM incidents WHERE organisation_id=? "
                "ORDER BY id LIMIT 5001", (oid,))]

    # ---- API keys + webhook ingest ----

    _API_KEY_SCOPES = ("ingest:write", "incidents:read", "incidents:write")

    @staticmethod
    def _api_key_row(row):
        out = dict(row)
        out.pop("key_hash", None)  # never returned after creation
        try:
            out["scopes"] = json.loads(out.pop("scopes_json") or "[]")
        except ValueError:
            out["scopes"] = []
        out["revoked"] = bool(out.get("revoked_at"))
        out["expired"] = bool(out.get("expires_at")
                              and out["expires_at"] <= now_iso())
        out["active"] = not out["revoked"] and not out["expired"]
        return out

    def _create_api_key_row(self, conn, user, name, scopes, expires_days):
        plaintext = "athrix_" + secrets.token_urlsafe(32)
        now = datetime.now(timezone.utc)
        expires = (fmt_iso(now + timedelta(days=int(expires_days)))
                   if expires_days else None)
        kid = conn.execute(
            "INSERT INTO api_keys (organisation_id, created_by, name, "
            "key_hash, key_prefix, scopes_json, created_at, expires_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (user["organisation_id"], user["id"], name,
             hashlib.sha256(plaintext.encode()).hexdigest(),
             plaintext[:14], json.dumps(scopes), fmt_iso(now),
             expires)).lastrowid
        row = self._api_key_row(conn.execute(
            "SELECT * FROM api_keys WHERE id=?", (kid,)).fetchone())
        # Plaintext is returned exactly once, here; only its SHA-256
        # hash and a short prefix are stored.
        return {**row, "api_key": plaintext,
                "note": "Copy this key now; it is shown only once and "
                        "cannot be retrieved later."}

    def create_api_key(self, token, name, scopes=None, expires_days=90):
        scopes = list(scopes) if scopes is not None else ["ingest:write"]
        bad = [s for s in scopes if s not in self._API_KEY_SCOPES]
        if bad:
            raise StoreError("Unknown scope(s): " + ", ".join(bad) +
                             ". Allowed: " +
                             ", ".join(self._API_KEY_SCOPES), status=422)
        if expires_days is not None and not (1 <= int(expires_days) <= 3650):
            raise StoreError("expires_days must be 1-3650.", status=422)
        with self._connect(write=True) as conn:
            u = self._user(conn, token)
            self._require_role(u, ("owner", "admin"))
            result = self._create_api_key_row(conn, u, name, scopes,
                                              expires_days)
            self._audit_only(conn, u, "api_key_created",
                             f"{name} scopes={','.join(scopes)}")
            return result

    def list_api_keys(self, token):
        with self._connect() as conn:
            u = self._user(conn, token)
            self._require_role(u, ("owner", "admin"))
            items = [self._api_key_row(r) for r in conn.execute(
                "SELECT * FROM api_keys WHERE organisation_id=? "
                "ORDER BY id DESC", (u["organisation_id"],))]
            return {"items": items, "api_keys": items}

    def revoke_api_key(self, token, key_id):
        with self._connect(write=True) as conn:
            u = self._user(conn, token)
            self._require_role(u, ("owner", "admin"))
            cur = conn.execute(
                "UPDATE api_keys SET revoked_at=? WHERE id=? AND "
                "organisation_id=? AND revoked_at IS NULL",
                (now_iso(), _canonical_id(key_id), u["organisation_id"]))
            if cur.rowcount == 0:
                row = conn.execute(
                    "SELECT id FROM api_keys WHERE id=? AND "
                    "organisation_id=?",
                    (_canonical_id(key_id), u["organisation_id"])).fetchone()
                if row is None:
                    raise StoreError("API key not found in your "
                                     "organisation.", status=404)
                return {"revoked": True, "id": _canonical_id(key_id),
                        "already_revoked": True}
            self._audit_only(conn, u, "api_key_revoked",
                             f"api_key {_canonical_id(key_id)}")
            return {"revoked": True, "id": _canonical_id(key_id)}

    def rotate_api_key(self, token, key_id, expires_days=90):
        with self._connect(write=True) as conn:
            u = self._user(conn, token)
            self._require_role(u, ("owner", "admin"))
            row = conn.execute(
                "SELECT * FROM api_keys WHERE id=? AND organisation_id=?",
                (_canonical_id(key_id), u["organisation_id"])).fetchone()
            if row is None:
                raise StoreError("API key not found in your "
                                 "organisation.", status=404)
            old = self._api_key_row(row)
            conn.execute("UPDATE api_keys SET revoked_at=? WHERE id=?",
                         (now_iso(), old["id"]))
            result = self._create_api_key_row(
                conn, u, old["name"], old["scopes"], expires_days)
            self._audit_only(conn, u, "api_key_rotated",
                             f"{old['name']} old_id={old['id']}")
            return {**result, "rotated_from": old["id"]}

    def authenticate_api_key(self, plaintext, required_scope=None):
        """401 for missing/invalid/revoked/expired, 403 wrong scope.
        The key itself is never logged or echoed."""
        if not plaintext:
            raise StoreError("API key required (X-API-Key header).",
                             status=401)
        digest = hashlib.sha256(plaintext.encode()).hexdigest()
        with self._connect(write=True) as conn:
            row = conn.execute(
                "SELECT * FROM api_keys WHERE key_hash=?",
                (digest,)).fetchone()
            if row is None or not hmac.compare_digest(
                    row["key_hash"], digest):
                raise StoreError("Invalid API key.", status=401)
            key = self._api_key_row(row)
            if key["revoked"]:
                raise StoreError("This API key has been revoked.",
                                 status=401)
            if key["expired"]:
                raise StoreError("This API key has expired.", status=401)
            if required_scope and required_scope not in key["scopes"]:
                raise StoreError(
                    f"This API key does not have the {required_scope} "
                    "scope.", status=403)
            conn.execute("UPDATE api_keys SET last_used_at=? WHERE id=?",
                         (now_iso(), key["id"]))
            creator = conn.execute(
                "SELECT * FROM users WHERE id=?",
                (key["created_by"],)).fetchone()
            key["creator"] = dict(creator) if creator else None
            return key

    def ingest_alert(self, key, service, title, severity, description,
                     source, fingerprint, secret_detected=False):
        org_id = key["organisation_id"]
        fp = fingerprint or hashlib.sha256(
            (service.strip().lower() + "|" +
             " ".join(title.strip().lower().split())).encode()).hexdigest()
        now = now_iso()
        with self._connect(write=True) as conn:
            existing = conn.execute(
                "SELECT a.*, i.status AS incident_status FROM alert_events a "
                "LEFT JOIN incidents i ON i.id=a.incident_id WHERE "
                "a.organisation_id=? AND a.fingerprint=? "
                "ORDER BY a.id DESC LIMIT 1", (org_id, fp)).fetchone()
            if existing and existing["incident_id"] and \
                    existing["incident_status"] != "resolved":
                conn.execute(
                    "UPDATE alert_events SET event_count=event_count+1, "
                    "last_seen_at=?, secret_detected=MAX(secret_detected, ?) "
                    "WHERE id=?",
                    (now, int(bool(secret_detected)), existing["id"]))
                inc = self._incident(conn, org_id, existing["incident_id"])
                count = conn.execute(
                    "SELECT event_count FROM alert_events WHERE id=?",
                    (existing["id"],)).fetchone()[0]
                return {"duplicate": True, "incident_id": inc["id"],
                        "count": count, "fingerprint": fp,
                        "secret_detected": bool(secret_detected),
                        "incident": normalise_incident(inc)}
            creator = key.get("creator") or {}
            iid = conn.execute(
                "INSERT INTO incidents (organisation_id, created_by, "
                "created_by_name, created_by_email, scenario_id, arc, "
                "service, title, symptoms, description, environment, "
                "severity, recent_change, logs_json, status, "
                "created_at_text, updated_at_text, priority, "
                "workflow_stage, sla_due_at, source, fingerprint) VALUES "
                "(?, ?, ?, ?, 'custom', '', ?, ?, ?, ?, 'production', ?, "
                "'', '[]', 'open', ?, ?, ?, 'new', ?, 'webhook', ?)",
                (org_id, key["created_by"], creator.get("name"),
                 creator.get("email"), service, title, description,
                 description, severity, now, now, priority_for(severity),
                 sla_due_for(now, severity), fp)).lastrowid
            conn.execute(
                "INSERT INTO alert_events (organisation_id, incident_id, "
                "api_key_id, fingerprint, source, service, title, severity, "
                "event_count, secret_detected, first_seen_at, last_seen_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)",
                (org_id, iid, key["id"], fp, source or "webhook", service,
                 title, severity, int(bool(secret_detected)), now, now))
            actor = {"organisation_id": org_id, "id": key["created_by"],
                     "name": f"API key: {key['name']}",
                     "email": creator.get("email")}
            self._add_timeline(conn, actor, {
                "kind": "alert_ingested", "incident_id": iid,
                "title": f"Alert ingested: {title}",
                "detail": f"{service} via {source or 'webhook'}",
                "event_at": now})
            self._notify(conn, org_id, None, "alert_ingested",
                         f"New alert: {title}", service, iid)
            inc = self._incident(conn, org_id, iid)
            return {"duplicate": False, "incident_id": iid, "count": 1,
                    "fingerprint": fp,
                    "secret_detected": bool(secret_detected),
                    "incident": normalise_incident(inc)}

    # ---- outbox (graceful degradation for memory retain) ----

    def enqueue_outbox(self, token, kind, payload, memory_key=None):
        with self._connect(write=True) as conn:
            u = self._user(conn, token)
            return self._enqueue_outbox_conn(conn, u["organisation_id"],
                                             kind, payload, memory_key)

    @staticmethod
    def _enqueue_outbox_conn(conn, org_id, kind, payload, memory_key=None):
        now = now_iso()
        oid_row = conn.execute(
            "INSERT INTO outbox (organisation_id, kind, memory_key, "
            "payload_json, status, attempts, next_retry_at, created_at, "
            "updated_at) VALUES (?, ?, ?, ?, 'pending', 0, ?, ?, ?)",
            (org_id, kind, memory_key, json.dumps(payload), now, now,
             now)).lastrowid
        return {"id": oid_row, "kind": kind, "memory_key": memory_key,
                "status": "pending", "attempts": 0, "queued": True}

    @staticmethod
    def _outbox_row(row, include_payload=False):
        out = dict(row)
        payload = out.pop("payload_json", "{}")
        if include_payload:
            try:
                out["payload"] = json.loads(payload or "{}")
            except ValueError:
                out["payload"] = {}
        return out

    def list_outbox(self, token, include_payload=False):
        with self._connect() as conn:
            u = self._user(conn, token)
            items = [self._outbox_row(r, include_payload) for r in
                     conn.execute(
                         "SELECT * FROM outbox WHERE organisation_id=? "
                         "ORDER BY id DESC LIMIT 200",
                         (u["organisation_id"],))]
            counts = {"pending": 0, "done": 0, "failed": 0}
            for r in conn.execute(
                    "SELECT status, COUNT(*) FROM outbox WHERE "
                    "organisation_id=? GROUP BY status",
                    (u["organisation_id"],)):
                counts[r[0]] = r[1]
            return {"items": items, "outbox": items, **counts}

    def pending_outbox(self, token):
        with self._connect() as conn:
            u = self._user(conn, token)
            return [self._outbox_row(r, include_payload=True)
                    for r in conn.execute(
                        "SELECT * FROM outbox WHERE organisation_id=? "
                        "AND status='pending' ORDER BY id LIMIT 50",
                        (u["organisation_id"],))]

    def update_outbox_result(self, token, outbox_id, success, error=None):
        with self._connect(write=True) as conn:
            u = self._user(conn, token)
            row = conn.execute(
                "SELECT * FROM outbox WHERE id=? AND organisation_id=?",
                (_canonical_id(outbox_id), u["organisation_id"])).fetchone()
            if row is None:
                raise StoreError("Outbox job not found.", status=404)
            attempts = int(row["attempts"] or 0) + 1
            now = datetime.now(timezone.utc)
            if success:
                status, next_retry, last_error = "done", None, None
            elif attempts >= 5:
                status, next_retry = "failed", None
                last_error = (error or "retain failed")[:500]
            else:
                status = "pending"
                # Exponential backoff: 1, 2, 4, 8 minutes.
                next_retry = fmt_iso(now + timedelta(
                    minutes=2 ** (attempts - 1)))
                last_error = (error or "retain failed")[:500]
            conn.execute(
                "UPDATE outbox SET status=?, attempts=?, next_retry_at=?, "
                "last_error=?, updated_at=? WHERE id=?",
                (status, attempts, next_retry, last_error, fmt_iso(now),
                 row["id"]))
            return self._outbox_row(conn.execute(
                "SELECT * FROM outbox WHERE id=?", (row["id"],)).fetchone())

    # ---- runbooks ----

    _STARTER_RUNBOOKS = [
        {"title": "Starter: database connection pool exhaustion",
         "service": "Database",
         "steps": ["Check active connections and pool wait queue",
                   "Identify long-running or leaked connections",
                   "Check recent deploys for connection handling changes",
                   "Raise pool size only with human approval and watch "
                   "database load",
                   "Verify error rate and pool wait time return to normal"],
         "guardrails": "Human approval required before pool changes. "
                       "Never restart the database as a first step."},
        {"title": "Starter: payments checkout errors",
         "service": "Payments",
         "steps": ["Check checkout error rate and payment provider status",
                   "Compare with the last deploy and config changes",
                   "Check database and cache health for the checkout path",
                   "Roll back the suspect change only with human approval",
                   "Verify a test checkout succeeds end to end"],
         "guardrails": "Human approval required for rollback or config "
                       "changes. Never disable payment verification."},
        {"title": "Starter: auth login failures",
         "service": "Auth",
         "steps": ["Check login error rate by error type",
                   "Verify identity provider / token signing health",
                   "Check recent auth config or certificate changes",
                   "Communicate status before forcing re-login",
                   "Verify login succeeds for a test account"],
         "guardrails": "Never disable authentication or MFA to restore "
                       "login. Human approval for config changes."},
    ]

    @staticmethod
    def _runbook_row(row):
        out = dict(row)
        try:
            out["steps"] = json.loads(out.pop("steps_json") or "[]")
        except ValueError:
            out["steps"] = []
        out["is_starter"] = bool(out.get("is_starter"))
        out["starter"] = out["is_starter"]
        return out

    def _seed_starter_runbooks(self, conn, user):
        now = now_iso()
        for rb in self._STARTER_RUNBOOKS:
            conn.execute(
                "INSERT INTO runbooks (organisation_id, title, service, "
                "steps_json, guardrails, is_starter, created_by, "
                "created_by_name, created_by_email, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?)",
                (user["organisation_id"], rb["title"], rb["service"],
                 json.dumps(rb["steps"]), rb["guardrails"], user["id"],
                 user["name"], user["email"], now, now))

    def list_runbooks(self, token):
        with self._connect(write=True) as conn:
            u = self._user(conn, token)
            oid = u["organisation_id"]
            count = conn.execute(
                "SELECT COUNT(*) FROM runbooks WHERE organisation_id=?",
                (oid,)).fetchone()[0]
            if count == 0:
                # Lazily seeded per organisation, labelled starter and
                # fully editable/deletable like any other runbook.
                self._seed_starter_runbooks(conn, u)
            items = [self._runbook_row(r) for r in conn.execute(
                "SELECT * FROM runbooks WHERE organisation_id=? "
                "ORDER BY id", (oid,))]
            return {"items": items, "runbooks": items}

    def create_runbook(self, token, title, service, steps, guardrails):
        with self._connect(write=True) as conn:
            u = self._user(conn, token)
            now = now_iso()
            rid = conn.execute(
                "INSERT INTO runbooks (organisation_id, title, service, "
                "steps_json, guardrails, is_starter, created_by, "
                "created_by_name, created_by_email, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?)",
                (u["organisation_id"], title, service, json.dumps(steps),
                 guardrails, u["id"], u["name"], u["email"], now,
                 now)).lastrowid
            row = self._runbook_row(conn.execute(
                "SELECT * FROM runbooks WHERE id=?", (rid,)).fetchone())
            self._audit_only(conn, u, "runbook_created", title)
            return {"runbook": row, **row}

    def _runbook(self, conn, org_id, runbook_id):
        row = conn.execute(
            "SELECT * FROM runbooks WHERE id=? AND organisation_id=?",
            (_canonical_id(runbook_id), org_id)).fetchone()
        if row is None:
            raise StoreError("Runbook not found in your organisation.",
                             status=404)
        return self._runbook_row(row)

    def get_runbook(self, token, runbook_id):
        with self._connect() as conn:
            u = self._user(conn, token)
            return self._runbook(conn, u["organisation_id"], runbook_id)

    @staticmethod
    def _effectiveness_entry(runbook, runs):
        verified = sum(1 for r in runs
                       if r["outcome_state"] == "verified_successful")
        temporary = sum(1 for r in runs
                        if r.get("raw_outcome") == "temporary")
        failed = sum(1 for r in runs if r["outcome_state"] == "failed")
        inconclusive = sum(1 for r in runs
                           if r["outcome_state"] == "inconclusive")
        decided = verified + failed
        rate = round(verified / decided, 3) if decided else None
        minutes = [r["minutes"] for r in runs if r.get("minutes")]
        if not runs:
            verdict = "untested"
        elif decided and rate >= 0.7 and verified >= 2:
            verdict = "proven"
        elif decided and rate < 0.4:
            verdict = "risky"
        else:
            verdict = "mixed"
        return {"runbook_id": runbook["id"], "title": runbook["title"],
                "service": runbook["service"], "runs": len(runs),
                "verified": verified, "failed": failed,
                "temporary": temporary, "inconclusive": inconclusive,
                "success_rate": rate,
                "avg_minutes": (round(sum(minutes) / len(minutes), 1)
                                if minutes else None),
                "last_outcome": (runs[0]["outcome_state"] if runs else None),
                "last_raw_outcome": (runs[0].get("raw_outcome")
                                     if runs else None),
                "verdict": verdict}

    def runbook_effectiveness(self, token):
        # list_runbooks lazily seeds starters first.
        books = self.list_runbooks(token)["items"]
        with self._connect() as conn:
            u = self._user(conn, token)
            items = []
            for rb in books:
                runs = [dict(r) for r in conn.execute(
                    "SELECT * FROM runbook_runs WHERE organisation_id=? "
                    "AND runbook_id=? ORDER BY id DESC",
                    (u["organisation_id"], rb["id"]))]
                items.append(self._effectiveness_entry(rb, runs))
            return {"items": items, "runbooks": items,
                    "effectiveness": items}

    def record_runbook_run(self, token, runbook_id, incident_id,
                           outcome_state, minutes, notes):
        """outcome_state may be 'temporary' (PDF wording): stored as
        failed with raw_outcome='temporary' preserved, never upgraded."""
        raw = outcome_state
        state = "failed" if outcome_state == "temporary" else outcome_state
        if state not in ("verified_successful", "failed", "inconclusive"):
            raise StoreError("outcome_state must be verified_successful, "
                             "failed, temporary or inconclusive.",
                             status=422)
        with self._connect(write=True) as conn:
            u = self._user(conn, token)
            oid = u["organisation_id"]
            rb = self._runbook(conn, oid, runbook_id)
            inc = None
            if incident_id is not None:
                inc = self._incident(conn, oid, incident_id)
            now = now_iso()
            memory_key = "RB-" + secrets.token_hex(6).upper()
            run_id = conn.execute(
                "INSERT INTO runbook_runs (organisation_id, runbook_id, "
                "incident_id, outcome_state, raw_outcome, minutes, notes, "
                "confirmed_by_name, confirmed_by_email, memory_key, "
                "created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (oid, rb["id"], inc["id"] if inc else None, state, raw,
                 minutes, notes, u["name"], u["email"], memory_key,
                 now)).lastrowid
            # Confirmed runbook learning becomes a recallable memory:
            # what worked, what failed, and what was only temporary.
            self._insert_memory(conn, oid, memory_key, {
                "arc": f"runbook-{rb['id']}",
                "service": rb["service"] or (inc or {}).get("service", ""),
                "title": f"Runbook: {rb['title']}",
                "symptoms": (inc or {}).get("symptoms", ""),
                "recent_change": (inc or {}).get("recent_change", ""),
                "fix_attempted": "; ".join(rb["steps"])[:2000],
                "outcome": {"verified_successful": "worked",
                            "failed": raw if raw == "temporary"
                            else "failed",
                            "inconclusive": "inconclusive"}[state],
                "outcome_state": state,
                "environment": (inc or {}).get("environment",
                                               "unspecified"),
                "evidence": notes,
                "confirmed_by_name": u["name"],
                "confirmed_by_email": u["email"], "confirmed_at": now,
                "source_incident_id": inc["id"] if inc else None,
                "recurrence": "", "root_cause": "",
                "recommended_fix": ("; ".join(rb["steps"])[:2000]
                                    if state == "verified_successful"
                                    else ""),
                "first_check": rb["steps"][0] if rb["steps"] else "",
                "severity": (inc or {}).get("severity", "unspecified"),
                "occurred_at": now, "simulated": False,
                "source": "runbook"})
            if inc:
                self._add_timeline(conn, u, {
                    "kind": "runbook_run", "incident_id": inc["id"],
                    "title": f"Runbook {rb['title']}: {raw}",
                    "detail": notes[:300], "event_at": now})
            else:
                self._audit_only(conn, u, "runbook_run",
                                 f"{rb['title']}: {raw}")
            run = dict(conn.execute(
                "SELECT * FROM runbook_runs WHERE id=?",
                (run_id,)).fetchone())
            memory = _memory_from_row(conn.execute(
                "SELECT * FROM incident_memories WHERE organisation_id=? "
                "AND memory_key=?", (oid, memory_key)).fetchone())
            runs = [dict(r) for r in conn.execute(
                "SELECT * FROM runbook_runs WHERE organisation_id=? AND "
                "runbook_id=? ORDER BY id DESC", (oid, rb["id"]))]
            return {"run": run, "runbook": rb, "memory": memory,
                    "effectiveness": self._effectiveness_entry(rb, runs),
                    "organisation_id": oid}

    # ---- postmortems ----

    def postmortem_data(self, token, incident_id):
        with self._connect() as conn:
            u = self._user(conn, token)
            oid = u["organisation_id"]
            inc = normalise_incident(self._incident(conn, oid, incident_id))
            notes = [dict(r) for r in conn.execute(
                "SELECT * FROM notes WHERE organisation_id=? AND "
                "incident_id=? ORDER BY id", (oid, inc["id"]))]
            actions = [_normalise_action(r) for r in conn.execute(
                "SELECT * FROM actions WHERE organisation_id=? AND "
                "incident_id=? ORDER BY id", (oid, inc["id"]))]
            memories = [_memory_from_row(r) for r in conn.execute(
                "SELECT * FROM incident_memories WHERE organisation_id=? "
                "AND source_incident_id=? ORDER BY id", (oid, inc["id"]))]
            pm = conn.execute(
                "SELECT * FROM postmortems WHERE organisation_id=? AND "
                "incident_id=?", (oid, inc["id"])).fetchone()
            return {"incident": inc, "notes": notes, "actions": actions,
                    "memories": memories,
                    "postmortem": self._postmortem_row(pm) if pm else None,
                    "organisation_id": oid}

    @staticmethod
    def _postmortem_row(row):
        out = dict(row)
        try:
            out["action_items"] = json.loads(
                out.pop("action_items_json") or "[]")
        except ValueError:
            out["action_items"] = []
        return out

    def save_postmortem(self, token, incident_id, fields, markdown,
                        learning_status, memory_key, memory_fields=None):
        with self._connect(write=True) as conn:
            u = self._user(conn, token)
            oid = u["organisation_id"]
            inc = self._incident(conn, oid, incident_id)
            now = now_iso()
            conn.execute(
                "INSERT INTO postmortems (organisation_id, incident_id, "
                "summary, root_cause, what_worked, what_failed, "
                "action_items_json, markdown, learning_status, memory_key, "
                "created_by, created_by_name, created_by_email, created_at, "
                "updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, "
                "?, ?) ON CONFLICT(organisation_id, incident_id) DO UPDATE "
                "SET summary=excluded.summary, "
                "root_cause=excluded.root_cause, "
                "what_worked=excluded.what_worked, "
                "what_failed=excluded.what_failed, "
                "action_items_json=excluded.action_items_json, "
                "markdown=excluded.markdown, "
                "learning_status=excluded.learning_status, "
                "memory_key=excluded.memory_key, "
                "updated_at=excluded.updated_at",
                (oid, inc["id"], fields.get("summary", ""),
                 fields.get("root_cause", ""),
                 fields.get("what_worked", ""),
                 fields.get("what_failed", ""),
                 json.dumps(fields.get("action_items") or []), markdown,
                 learning_status, memory_key, u["id"], u["name"],
                 u["email"], now, now))
            if memory_fields is not None:
                # Replace any earlier postmortem memory for this
                # incident so recall sees the latest learning once.
                conn.execute(
                    "DELETE FROM incident_memories WHERE "
                    "organisation_id=? AND source_incident_id=? AND "
                    "source='postmortem'", (oid, inc["id"]))
                self._insert_memory(conn, oid, memory_key, memory_fields)
            self._add_timeline(conn, u, {
                "kind": "postmortem_saved", "incident_id": inc["id"],
                "title": f"Postmortem saved for {inc['title']}",
                "detail": f"Learning: {learning_status}",
                "event_at": now})
            self._notify(conn, oid, None, "postmortem_saved",
                         f"Postmortem: {inc['title']}", learning_status,
                         inc["id"], exclude_user_id=u["id"])
            pm = self._postmortem_row(conn.execute(
                "SELECT * FROM postmortems WHERE organisation_id=? AND "
                "incident_id=?", (oid, inc["id"])).fetchone())
            return {"postmortem": pm, "organisation_id": oid,
                    "incident": normalise_incident(inc)}

    # ---- intelligence overview ----

    def _intelligence_rows(self, conn, oid):
        incidents = [normalise_incident(r) for r in conn.execute(
            "SELECT * FROM incidents WHERE organisation_id=? ORDER BY id",
            (oid,))]
        memories = self._memories(conn, oid)
        deps = [dict(r) for r in conn.execute(
            "SELECT * FROM service_dependencies WHERE organisation_id=?",
            (oid,))]
        return incidents, memories, deps

    @staticmethod
    def _blast_radius(deps):
        """dependents[X] = services that (transitively) depend on X."""
        direct = {}
        crit = {}
        for d in deps:
            direct.setdefault(d["depends_on"], set()).add(d["service"])
            crit[(d["service"], d["depends_on"])] = d["criticality"]
        weight = {"critical": 3, "high": 2, "medium": 1, "low": 0.5}
        out = []
        for service in sorted(direct):
            seen, stack = set(), list(direct[service])
            while stack:
                cur = stack.pop()
                if cur in seen or cur == service:
                    continue
                seen.add(cur)
                stack.extend(direct.get(cur, ()))
            score = round(sum(weight.get(crit.get((s, service), "medium"),
                                         1) for s in seen), 1)
            out.append({"service": service,
                        "dependents": sorted(seen), "score": score})
        return sorted(out, key=lambda x: -x["score"])

    def runbook_recommendations(self, token, service=None):
        books = self.list_runbooks(token)["items"]
        eff = {e["runbook_id"]: e
               for e in self.runbook_effectiveness(token)["items"]}
        with self._connect() as conn:
            u = self._user(conn, token)
            oid = u["organisation_id"]
            incidents, memories, _ = self._intelligence_rows(conn, oid)
            runs = [dict(r) for r in conn.execute(
                "SELECT * FROM runbook_runs WHERE organisation_id=?",
                (oid,))]
        services = [service] if service else sorted(
            {i["service"] for i in incidents if i["status"] != "resolved"}
            | {b["service"] for b in books if b["service"]})
        recs = []
        for svc in services:
            candidates = [b for b in books
                          if b["service"].lower() == svc.lower()]
            if not candidates:
                continue
            def rank(b):
                e = eff[b["id"]]
                return (e["success_rate"] is not None,
                        e["success_rate"] or 0, e["verified"], e["runs"])
            best = max(candidates, key=rank)
            e = eff[best["id"]]
            # Baseline: how long comparable work took without this
            # runbook succeeding — failed/inconclusive run minutes for
            # the service, else resolved-incident durations. Honest
            # estimate only when both sides have real data.
            baseline_pool = [r["minutes"] for r in runs
                             if r.get("minutes")
                             and r["outcome_state"] != "verified_successful"]
            basis = "average minutes of failed/inconclusive runbook runs"
            if not baseline_pool:
                durations = []
                for i in incidents:
                    if i["service"].lower() == svc.lower() \
                            and i["status"] == "resolved":
                        c, up = parse_iso(i["created_at_text"]), \
                            parse_iso(i["updated_at_text"])
                        if c and up and up > c:
                            durations.append(
                                (up - c).total_seconds() / 60)
                baseline_pool = durations
                basis = "average resolved-incident duration for service"
            baseline = (round(sum(baseline_pool) / len(baseline_pool), 1)
                        if baseline_pool else None)
            saved = (max(0, round(baseline - e["avg_minutes"], 1))
                     if baseline is not None and e["avg_minutes"]
                     else None)
            if e["runs"]:
                reason = (f"{e['verified']}/{e['runs']} confirmed runs "
                          f"verified successful (verdict: {e['verdict']})")
            else:
                reason = ("Starter runbook for this service; untested "
                          "until an engineer confirms a run outcome")
            recs.append({
                "service": svc, "runbook_id": best["id"],
                "title": best["title"], "success_rate": e["success_rate"],
                "verdict": e["verdict"], "avg_minutes": e["avg_minutes"],
                "baseline_minutes": baseline,
                "estimated_minutes_saved": saved,
                "time_saved_estimate": saved,
                "estimate_basis": basis if saved is not None else None,
                "reason": reason})
        return recs

    def intelligence_overview(self, token):
        with self._connect() as conn:
            u = self._user(conn, token)
            oid = u["organisation_id"]
            incidents, memories, deps = self._intelligence_rows(conn, oid)
            outbox = {"pending": 0, "failed": 0}
            for r in conn.execute(
                    "SELECT status, COUNT(*) FROM outbox WHERE "
                    "organisation_id=? GROUP BY status", (oid,)):
                if r[0] in outbox:
                    outbox[r[0]] = r[1]
        # Recurrence risk per service from real org data only.
        by_service = {}
        for i in incidents:
            by_service.setdefault(i["service"], []).append(i)
        mem_by_service = {}
        for m in memories:
            if m.get("service"):
                mem_by_service.setdefault(m["service"], []).append(m)
        recurrence = []
        for svc in sorted(set(by_service) | set(mem_by_service)):
            incs = by_service.get(svc, [])
            mems = mem_by_service.get(svc, [])
            failed = sum(1 for m in mems
                         if m.get("outcome_state") in ("failed",
                                                       "inconclusive"))
            temporary = sum(1 for m in mems
                            if m.get("outcome") == "temporary")
            open_inc = sum(1 for i in incs if i["status"] != "resolved")
            score = min(100, len(incs) * 8 + open_inc * 10
                        + failed * 12 + temporary * 8)
            reasons = []
            if len(incs) >= 2:
                reasons.append(f"{len(incs)} incidents recorded")
            if open_inc:
                reasons.append(f"{open_inc} still open")
            if failed:
                reasons.append(f"{failed} failed/inconclusive fixes "
                               "remembered")
            if temporary:
                reasons.append(f"{temporary} temporary fixes that "
                               "recurred")
            if not reasons:
                reasons.append("No recurrence signals yet")
            recurrence.append({
                "service": svc, "score": score,
                "level": ("high" if score >= 60 else
                          "medium" if score >= 30 else "low"),
                "reasons": reasons, "incidents": len(incs),
                "open_incidents": open_inc, "failed_fixes": failed,
                "temporary_fixes": temporary,
                "memories": len(mems)})
        recurrence.sort(key=lambda x: -x["score"])
        # Similar-incident graph (bounded).
        nodes = [{"id": i["id"], "title": i["title"],
                  "service": i["service"], "status": i["status"],
                  "severity": i["severity"],
                  "workflow_stage": i["workflow_stage"]}
                 for i in incidents[-50:]]
        def tokens(i):
            return {w for w in re.findall(r"[a-z0-9]+",
                    (i["title"] + " " + (i.get("symptoms") or "")).lower())
                    if len(w) > 3}
        recent = incidents[-50:]
        edges = []
        for a in range(len(recent)):
            for b in range(a + 1, len(recent)):
                ia, ib = recent[a], recent[b]
                ta, tb = tokens(ia), tokens(ib)
                jaccard = (len(ta & tb) / len(ta | tb)) if ta | tb else 0
                same_arc = bool(ia.get("arc") and ia["arc"] == ib.get("arc"))
                if same_arc or jaccard >= 0.3:
                    edges.append({
                        "source": ia["id"], "target": ib["id"],
                        "weight": round(max(jaccard, 0.5 if same_arc else 0),
                                        3),
                        "reason": ("same_arc" if same_arc
                                   else "similar_symptoms"),
                        "same_service": ia["service"] == ib["service"]})
                if len(edges) >= 100:
                    break
            if len(edges) >= 100:
                break
        # What changed: incidents grouped by reported recent change.
        changes = {}
        for i in incidents:
            change = (i.get("recent_change") or "").strip()
            if change:
                entry = changes.setdefault(
                    change, {"change": change, "incidents": 0,
                             "services": set()})
                entry["incidents"] += 1
                entry["services"].add(i["service"])
        what_changed = sorted(
            ({**v, "services": sorted(v["services"])}
             for v in changes.values()),
            key=lambda x: -x["incidents"])[:20]
        return {
            "recurrence_risk": recurrence,
            "blast_radius": self._blast_radius(deps),
            "similar_graph": {"nodes": nodes, "edges": edges},
            "runbook_recommendations": self.runbook_recommendations(token),
            "what_changed": what_changed,
            "sla": self._sla_counts(incidents),
            "outbox": outbox,
            "note": "Computed from this organisation's stored incidents, "
                    "memories, dependencies and runbook runs. Empty "
                    "lists mean no data yet, not zero risk."}

    # ---- SHIELD / SELF-HEAL / FUTUREGUARD (P1/P2) ----
    # No new tables: security/recovery/prediction events live in the
    # existing audit + notifications tables (org-scoped), and a
    # confirmed FUTUREGUARD outcome becomes a normal memory row so it
    # is recallable through the same provider path as any outcome.

    _SECURITY_ACTIONS = (
        "login_failed", "shield_prompt_injection", "api_key_created",
        "api_key_revoked", "api_key_rotated", "org_settings_updated",
        "retention_purge", "security_confirmed",
        "futureguard_ack", "futureguard_outcome_occurred",
        "futureguard_outcome_prevented",
        "futureguard_outcome_false_alarm", "selfheal_recover")

    def record_failed_login(self, email, ip=None):
        """Audit a failed sign-in against the account's organisation
        and notify the org at threshold crossings (5, 10, 15... in
        15 minutes). Unknown emails record nothing (no organisation
        to attribute to, and no enumeration oracle: the login response
        is unchanged either way). Returns the recent count or None."""
        email = (email or "").strip().lower()
        with self._connect(write=True) as conn:
            row = conn.execute("SELECT * FROM users WHERE email = ?",
                               (email,)).fetchone()
            if row is None:
                return None
            user = dict(row)
            self._audit_only(
                conn, user, "login_failed",
                "Failed sign-in attempt"
                + (f" from {ip}" if ip else ""))
            cutoff = fmt_iso(datetime.now(timezone.utc)
                             - timedelta(minutes=15))
            count = conn.execute(
                "SELECT COUNT(*) FROM audit WHERE organisation_id=? "
                "AND action='login_failed' AND actor_email=? "
                "AND event_at>=?",
                (user["organisation_id"], email, cutoff)).fetchone()[0]
            if count >= 5 and count % 5 == 0:
                self._notify(
                    conn, user["organisation_id"], None,
                    "security_suspicious",
                    f"Suspicious sign-in activity: {count} failed "
                    f"attempts for {email} in 15 minutes",
                    "ATHRIX SHIELD: confirm with the account owner. "
                    "No account was auto-disabled; revoke sessions "
                    "or reset the password if unrecognised.")
            return count

    def audit_and_notify(self, token, action, detail, kind=None,
                         title=None):
        """One org-scoped audit row (+ optional org notification).
        Used by SHIELD/SELF-HEAL/FUTUREGUARD events."""
        with self._connect(write=True) as conn:
            u = self._user(conn, token)
            self._audit_only(conn, u, action, detail[:1000])
            if kind:
                self._notify(conn, u["organisation_id"], None, kind,
                             (title or detail)[:300], detail[:1000])
            return {"organisation_id": u["organisation_id"],
                    "actor_email": u["email"], "action": action}

    def record_org_event(self, org_id, action, detail,
                         actor_name="api-key", actor_email=None):
        """Audit row without a session user (e.g. API-key ingest)."""
        with self._connect(write=True) as conn:
            conn.execute(
                "INSERT INTO audit (organisation_id, user_id, "
                "actor_name, actor_email, action, detail, event_at) "
                "VALUES (?, NULL, ?, ?, ?, ?, ?)",
                (org_id, actor_name, actor_email, action,
                 detail[:1000], now_iso()))
            return {"organisation_id": org_id, "action": action}

    def shield_data(self, token):
        """Org-scoped SHIELD aggregates. Owner/admin only: this
        surfaces audit-derived security events, which members cannot
        read through /api/audit either."""
        with self._connect() as conn:
            u = self._user(conn, token)
            self._require_role(u, ("owner", "admin"))
            oid = u["organisation_id"]
            org = self._org(conn, oid)
            now = now_iso()
            sessions = conn.execute(
                "SELECT COUNT(*) FROM sessions s JOIN users usr "
                "ON usr.id=s.user_id WHERE usr.organisation_id=? "
                "AND s.expires_at>?", (oid, now)).fetchone()[0]
            soon = fmt_iso(datetime.now(timezone.utc)
                           + timedelta(days=14))
            keys = [self._api_key_row(r) for r in conn.execute(
                "SELECT * FROM api_keys WHERE organisation_id=?",
                (oid,))]
            marks = ",".join("?" * len(self._SECURITY_ACTIONS))
            events = [dict(r) for r in conn.execute(
                f"SELECT * FROM audit WHERE organisation_id=? AND "
                f"action IN ({marks}) ORDER BY id DESC LIMIT 50",
                (oid, *self._SECURITY_ACTIONS))]
            cutoff = fmt_iso(datetime.now(timezone.utc)
                             - timedelta(minutes=15))
            failed_recent = conn.execute(
                "SELECT COUNT(*) FROM audit WHERE organisation_id=? "
                "AND action='login_failed' AND event_at>=?",
                (oid, cutoff)).fetchone()[0]
            notifications = [self._notification_row(r) for r in
                             conn.execute(
                                 "SELECT * FROM notifications WHERE "
                                 "organisation_id=? AND user_id=? AND "
                                 "kind LIKE 'security%' ORDER BY id "
                                 "DESC LIMIT 20", (oid, u["id"]))]
            users = conn.execute(
                "SELECT COUNT(*), COALESCE(SUM(mfa_enabled),0) FROM "
                "users WHERE organisation_id=?", (oid,)).fetchone()
            return {
                "organisation_id": oid, "role": u.get("role"),
                "mfa_required": bool(org["mfa_required"]),
                "users": users[0], "users_mfa_enabled": users[1],
                "sessions_active": sessions,
                "api_keys": {
                    "active": sum(1 for k in keys if k["active"]),
                    "expiring_within_14d": sum(
                        1 for k in keys if k["active"]
                        and k.get("expires_at")
                        and k["expires_at"] <= soon),
                    "revoked": sum(1 for k in keys if k["revoked"]),
                    "expired": sum(1 for k in keys if k["expired"])},
                "failed_logins_recent": failed_recent,
                "recent_security_events": events,
                "security_notifications": notifications}

    def selfheal_data(self, token):
        """Org-scoped SELF-HEAL aggregates: outbox state, recent
        failed operations and the recovery log (audit-derived)."""
        with self._connect() as conn:
            u = self._user(conn, token)
            oid = u["organisation_id"]
            counts = {"pending": 0, "done": 0, "failed": 0}
            for r in conn.execute(
                    "SELECT status, COUNT(*) FROM outbox WHERE "
                    "organisation_id=? GROUP BY status", (oid,)):
                counts[r[0]] = r[1]
            cutoff = fmt_iso(datetime.now(timezone.utc)
                             - timedelta(hours=24))
            failed_ops = conn.execute(
                "SELECT COUNT(*) FROM outbox WHERE organisation_id=? "
                "AND status='failed' AND updated_at>=?",
                (oid, cutoff)).fetchone()[0]
            recovery_log = [dict(r) for r in conn.execute(
                "SELECT * FROM audit WHERE organisation_id=? AND "
                "action='selfheal_recover' ORDER BY id DESC LIMIT 20",
                (oid,))]
            return {"organisation_id": oid, "outbox": counts,
                    "failed_ops_recent": failed_ops,
                    "recovery_log": recovery_log}

    def futureguard_events(self, token):
        """Latest ack/outcome per service from audit (detail is
        'service: ...' by construction in main.py)."""
        with self._connect() as conn:
            u = self._user(conn, token)
            rows = [dict(r) for r in conn.execute(
                "SELECT * FROM audit WHERE organisation_id=? AND "
                "action LIKE 'futureguard_%' ORDER BY id DESC "
                "LIMIT 200", (u["organisation_id"],))]
            return rows

    def insert_learning_memory(self, token, memory_key, fields):
        """Persist a confirmed learning (e.g. FUTUREGUARD outcome)
        as a normal memory row; caller retains via provider/outbox."""
        with self._connect(write=True) as conn:
            u = self._user(conn, token)
            oid = u["organisation_id"]
            fields = {**fields,
                      "confirmed_by_name": u["name"],
                      "confirmed_by_email": u["email"]}
            self._insert_memory(conn, oid, memory_key, fields)
            memory = _memory_from_row(conn.execute(
                "SELECT * FROM incident_memories WHERE "
                "organisation_id=? AND memory_key=?",
                (oid, memory_key)).fetchone())
            return {"memory": memory, "organisation_id": oid}
