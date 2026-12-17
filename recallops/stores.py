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
                     "recent_change": "", "logs": [], "status": "open"}

_REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = _REPO_ROOT / "athrix.db"
# Pre-rename database file: honoured when it exists and athrix.db does not,
# so existing installs keep their data after the rename.
_LEGACY_DB_PATH = _REPO_ROOT / "project-k.db"
PBKDF2_ITERATIONS = 600_000  # OWASP guidance for PBKDF2-HMAC-SHA256
SESSION_TTL_SECONDS = 24 * 60 * 60  # 24h absolute expiry (was 7 days)
SCHEMA_VERSION = 4

_SCHEMA = """
CREATE TABLE IF NOT EXISTS organisations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    created_at_text TEXT NOT NULL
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
    expires_at TEXT NOT NULL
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
    updated_at_text TEXT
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
"""


# Columns added after the base schema; migration adds any that are
# missing on an older database file (fresh files get them from _SCHEMA).
_MIGRATION_COLUMNS = {
    "incidents": {"payload_hash": "TEXT"},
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
    "mfa_recovery_codes", "mfa_challenges", "sso_states"}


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
                for v, name in ((1, "base-schema"), (2, "ml-pattern-tables"),
                                (3, "idempotency-payload-hash"),
                                (4, "mfa-sso")):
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
        return dict(conn.execute("SELECT * FROM organisations WHERE id = ?",
                                 (org_id,)).fetchone())

    def _new_session(self, conn, user_id):
        token = secrets.token_urlsafe(32)
        now = datetime.now(timezone.utc)
        conn.execute(
            "INSERT INTO sessions (user_id, token_hash, created_at, expires_at) "
            "VALUES (?, ?, ?, ?)",
            (user_id, _token_hash(token),
             now.strftime("%Y-%m-%dT%H:%M:%SZ"),
             (now + timedelta(seconds=self.session_ttl_seconds)
              ).strftime("%Y-%m-%dT%H:%M:%SZ")))
        return token  # only its SHA-256 hash is stored

    def signup(self, name, email, password, org_name):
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
            return {"token": self._new_session(conn, user_id),
                    "user": self._public_user(user),
                    "organisation": self._org(conn, org_id)}

    def login(self, email, password):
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
            return self._session_result(conn, user)

    def _session_result(self, conn, user):
        conn.execute("DELETE FROM sessions WHERE expires_at <= ?",
                     (now_iso(),))
        # Cap live sessions per user (oldest revoked first).
        conn.execute(
            "DELETE FROM sessions WHERE user_id=? AND id NOT IN "
            "(SELECT id FROM sessions WHERE user_id=? "
            "ORDER BY id DESC LIMIT 4)", (user["id"], user["id"]))
        return {"token": self._new_session(conn, user["id"]),
                "user": self._public_user(user),
                "organisation": self._org(conn, user["organisation_id"])}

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

            return {"user": self._public_user(u),
                    "organisation": self._org(conn, oid),
                    "memories": self._memories(conn, oid),
                    "incidents": [normalise_incident(i) for i in rows("incidents")],
                    "notes": rows("notes"),
                    "actions": [_normalise_action(a) for a in rows("actions")],
                    "timeline": rows("timeline", "id DESC")}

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
                "status, created_at_text, updated_at_text) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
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
                 incident.get("updated_at_text") or now)).lastrowid
            event = self._add_timeline(conn, u, {**timeline, "incident_id": iid})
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
                "UPDATE incidents SET status = ?, updated_at_text = ? WHERE id = ?",
                ("resolved" if state == "verified_successful" else "open",
                 now, inc["id"]))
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

    def list_incidents_page(self, token, limit=50, offset=0, status=None):
        if not (1 <= int(limit) <= 200) or int(offset) < 0:
            raise StoreError("limit must be 1-200 and offset >= 0.",
                             status=422)
        if status not in (None, "open", "resolved"):
            raise StoreError("status must be open or resolved.", status=422)
        limit = int(limit); offset = int(offset)
        with self._connect() as conn:
            u = self._user(conn, token); oid = u["organisation_id"]
            where = "organisation_id = ?"; args = [oid]
            if status:
                where += " AND status = ?"; args.append(status)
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
