"""ATHRIX (codename RecallOps) — local FastAPI app + SQLite + Hindsight.

AI-Powered Self-Learning Incident Intelligence Agent.
Team: Dasari Sumith — Team Leader, Mohammad Rehan Ali, G. Sree Satvik Reddy.
The Python package stays ``recallops`` on purpose: renaming it would break
imports, the Hindsight document_ids/bank prefix and every doc reference for
zero user benefit.

Browser -> this app (static dist/ + /api) -> a persistent local SQLite file
(structured records + auth, stdlib sqlite3, no account needed) and, when
enabled, Hindsight (semantic memory, server-side key only). The primary way
to run it is on a laptop; SQLite is not a memory substitute, and no
serverless host with an ephemeral filesystem is claimed to persist the file.

The consolidated-call shape is kept because it is simply good design: one
bootstrap payload feeds the pages, diagnosis rides on the incident-create
response, and there is no polling anywhere. Full contract:
docs/API_CONTRACT.md.

Local:  ./run.sh   (or: uvicorn app:app --reload)
"""
import csv
import hmac
import io
import json
import logging
import os
import re
import secrets
import shutil
import threading
import time
import uuid
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

try:  # local .env convenience
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from .agent import (check_dangerous, deploy_risk_check,  # noqa: E402
                    diagnose_with_memory, diagnose_without_memory,
                    evidence_payload)
from .benchmark import run_benchmark  # noqa: E402
from .llm import llm_status, reason_about  # noqa: E402
from .memory import (MemoryUnavailable, get_provider,  # noqa: E402
                     validate_memory_config)
from .pattern_ml import (MODEL_VERSION as ML_MODEL_VERSION, PatternModel,
                         generate_evaluation_corpus,
                         generate_training_corpus, leakage_report, train_model)
from .outcomes import (CONFIRMED_STATES, OUTCOME_STATES, STATE_TO_RAW,  # noqa: E402
                       label_for, state_for_raw)
from . import sso as _sso  # noqa: E402
from .safety import redact, redact_all  # noqa: E402
from .shield import (CircuitBreaker, build_futureguard,  # noqa: E402
                     dependency_risk_map, derive_security_alerts,
                     scan_fields, secret_checks,
                     strip_prompt_injection, validate_recovery_action)
from .seed_data import (BENCHMARK_CASES, DEPLOY_EXAMPLES, SCENARIOS,
                        SEED_MEMORIES, SERVICES)  # noqa: E402
from .stores import SQLiteStore, StoreError, now_iso, payload_hash  # noqa: E402

VERSION = "2.0.0"
TEAM = [{"name": "Dasari Sumith", "role": "Team Leader"},
        {"name": "Mohammad Rehan Ali", "role": "Team member"},
        {"name": "G. Sree Satvik Reddy", "role": "Team member"}]
ENVIRONMENTS = ["production", "staging", "development", "testing",
                "simulated", "other", "unspecified"]
SEVERITIES = ["critical", "high", "medium", "low", "unspecified"]
LIMITS = {"title": 200, "service": 100, "description_or_symptoms": 5000,
          "recent_change": 2000, "log_lines": 200, "log_line": 1000,
          "log_excerpt": 20000, "note": 5000, "action_text": 2000,
          "evidence": 5000, "query": 2000, "client_request_id": 100}

# The only structured store: persistent local SQLite (ATHRIX_DB_PATH,
# default athrix.db in the repo root). Real data, no account needed.
store = SQLiteStore()

# SELF-HEAL process state: uptime, memory-provider circuit breaker
# (bounded; opens after consecutive provider failures, half-opens
# after a cooldown — callers queue to the outbox, never loop), and
# the last human-requested recovery per organisation.
_PROCESS_STARTED = time.time()
_MEMORY_BREAKER = CircuitBreaker(threshold=5, cooldown_s=60.0)
_LAST_RECOVERY = {}
_RECOVERY_IN_PROGRESS = set()
_RECOVERY_LOCK = threading.Lock()


def _provider_guard(provider):
    """Fail fast (retryable, queueable) when the breaker is open for
    a remote provider. Local mock memory is never blocked."""
    if getattr(provider, "is_hindsight", False) \
            and not _MEMORY_BREAKER.allow():
        raise MemoryUnavailable(
            "Memory provider circuit breaker is open after repeated "
            "failures; intake is preserved and retains queue in the "
            "outbox for bounded retry.", retryable=True,
            operation="circuit_breaker")


def _record_provider(provider, success):
    if success:
        _MEMORY_BREAKER.record_success()
    else:
        _MEMORY_BREAKER.record_failure()


_ML_MODEL = None
_ML_RECORD = None
_ML_LOCK = threading.Lock()


def _ensure_ml_model():
    """Train (deterministic, synthetic patterns) once per process and
    persist model + evaluation metadata in SQLite. The training corpus is
    generated from pattern templates distinct from the 78 seed stories and
    26 benchmark cases; leakage against both is measured and stored."""
    global _ML_MODEL, _ML_RECORD
    with _ML_LOCK:
        return _ensure_ml_model_locked()


def _ensure_ml_model_locked():
    global _ML_MODEL, _ML_RECORD
    if _ML_MODEL is not None:
        return _ML_MODEL, _ML_RECORD
    try:
        existing = store.latest_ml_model()
    except StoreError:
        existing = None  # corrupt record: retrain, never serve it
    if existing and existing.get("version") == ML_MODEL_VERSION:
        try:
            _ML_MODEL = PatternModel.from_dict(existing["artifact"])
            _ML_RECORD = existing
            return _ML_MODEL, _ML_RECORD
        except (ValueError, KeyError, TypeError):
            pass  # retrain below; never serve a corrupt artifact
    model = train_model()
    metrics = dict(model.metadata.get("metrics") or {})
    train_texts = [e["text"] for e in generate_training_corpus()]
    eval_texts = [e["text"] for e in
                  generate_evaluation_corpus()["examples"]]
    external = [f"{m.get('title','')} {m.get('symptoms','')} "
                f"{m.get('root_cause','')} {m.get('fix_attempted','')}"
                for m in SEED_MEMORIES]
    external += [f"{c.get('service','')} {c.get('symptoms','')}"
                 for c in BENCHMARK_CASES]
    external += [f"{x.get('service','')} {x.get('title','')} "
                 f"{x.get('symptoms','')}" for x in SCENARIOS]
    leak = leakage_report(train_texts, eval_texts, external_texts=external)
    if not leak.get("passed"):
        raise RuntimeError("Pattern-model leakage check failed; refusing "
                           "to persist or serve the model.")
    metrics["external_leakage"] = leak
    metrics["evaluation_examples"] = leak.get("eval_size")
    metrics["ood_rejection_rate"] = (metrics.get("ood") or {}).get(
        "rejection_rate")
    metrics["max_train_eval_similarity"] = (
        (leak.get("train_eval") or {}).get("max_jaccard"))
    ext = leak.get("train_external") or {}
    metrics["max_train_seed_similarity"] = ext.get("max_jaccard")
    record = store.save_ml_model(
        model_key="pattern-ml", version=ML_MODEL_VERSION,
        algorithm=model.metadata.get("algorithm", "multinomial naive bayes"),
        artifact=model.to_dict(), metrics=metrics,
        training_examples=model.metadata.get("train_size", 0),
        vocabulary_size=model.metadata.get("vocab_size", 0),
        categories=model.metadata.get("categories", []),
        data_note="Synthetic pattern-template corpus, distinct from seed "
                  "stories and benchmark cases; advisory only.")
    store.record_ml_evaluation(record["id"], metrics)
    _ML_MODEL, _ML_RECORD = model, {**record, "metrics": metrics}
    return _ML_MODEL, _ML_RECORD


def _ml_summary(train=False):
    """train=False (health/config): read-only — never trains or writes
    on an unauthenticated request; reports the persisted model or that
    it trains on first authenticated use."""
    try:
        if train:
            model, record = _ensure_ml_model()
        elif _ML_RECORD is not None:
            record = _ML_RECORD
        else:
            try:
                record = store.latest_ml_model(include_artifact=False)
            except StoreError:
                record = None
            if not record or record.get("version") != ML_MODEL_VERSION:
                return {"available": False, "version": ML_MODEL_VERSION,
                        "note": "Pattern model trains on first "
                                "authenticated use; health/config do not "
                                "train or write."}
        m = record.get("metrics") or {}
        return {"available": True, "version": ML_MODEL_VERSION,
                "algorithm": record.get("algorithm"),
                "training_examples": record.get("training_examples"),
                "vocabulary_size": record.get("vocabulary_size"),
                "categories": record.get("categories"),
                "accuracy": m.get("accuracy"),
                "top3_accuracy": m.get("top3_accuracy"),
                "ood_rejection_rate": (m.get("ood") or {}).get("rejection_rate"),
                "caveat": "Trained on synthetic pattern templates distinct "
                          "from the seed stories and benchmark cases. "
                          "Advisory only; not Hindsight memory."}
    except Exception as e:  # honest degraded state, never invented
        return {"available": False, "version": ML_MODEL_VERSION,
                "error": f"Pattern model unavailable ({type(e).__name__})."}


def _ml_for_incident(token, incident):
    try:
        model, record = _ensure_ml_model()
        parts = [str(incident.get(k) or "") for k in
                 ("service", "title", "recent_change")]
        symptoms = str(incident.get("symptoms") or "")
        description = str(incident.get("description") or "")
        parts.append(symptoms)
        if description and description != symptoms:
            parts.append(description)
        text = " ".join(parts)
        logs = " ".join(list(dict.fromkeys(
            incident.get("logs") or []))[:50])
        prediction = model.predict(f"{text} {logs}")
        try:
            store.record_ml_prediction(token, incident["id"],
                                       record.get("id"), prediction)
        except Exception as e:  # advisory still returned; never silent
            _request_logger.warning(
                "ml prediction audit persistence failed: %s",
                type(e).__name__)
        return {**prediction, "model_version": ML_MODEL_VERSION,
                "advisory_only": True, "auto_execute": False,
                "note": "Pattern model trained on synthetic templates, "
                        "distinct from seed/benchmark data. It does not "
                        "replace Hindsight memory; the engineer decides."}
    except Exception as e:
        return {"available": False, "advisory_only": True,
                "error": f"Pattern model unavailable ({type(e).__name__})."}

# No hard-coded account: users sign up fresh; seed_demo on signup
# (or POST /api/seed-demo) loads the simulated stories into their org.

_PRODUCTION = (os.getenv("ATHRIX_ENV", "").strip().lower()
               in ("production", "hosted", "prod")
               # Fail closed (SEC-07): hosted platforms inject
               # RAILWAY_*/RENDER/FLY_APP_NAME/DYNO; treat as
               # production unless explicitly development.
               or (os.getenv("ATHRIX_ENV", "").strip().lower()
                   not in ("development", "dev", "local", "test")
                   and any(os.getenv(k) for k in
                           ("RAILWAY_ENVIRONMENT", "RENDER",
                            "FLY_APP_NAME", "DYNO"))))
app = FastAPI(title="ATHRIX — AI-Powered Self-Learning Incident "
                    "Intelligence Agent (codename RecallOps)", version=VERSION,
              docs_url=None if _PRODUCTION else "/docs",
              redoc_url=None if _PRODUCTION else "/redoc",
              openapi_url=None if _PRODUCTION else "/openapi.json")

# Request correlation + safe structured logging (PDF Phase 2). The log
# line carries method/path/status/latency/request_id ONLY: never query
# strings, payloads, tokens or secrets.
_request_logger = logging.getLogger("recallops.requests")
_request_logger.setLevel(logging.INFO)
if not _request_logger.handlers and not logging.getLogger().handlers:
    _request_logger.addHandler(logging.StreamHandler())
_REQUEST_ID_RE = re.compile(r"[A-Za-z0-9._-]{1,100}")


def _request_id(request):
    rid = getattr(request.state, "request_id", None)
    if not rid:
        supplied = request.headers.get("x-request-id", "")
        rid = supplied if _REQUEST_ID_RE.fullmatch(supplied) else uuid.uuid4().hex
        request.state.request_id = rid
    return rid


# --- security: headers on EVERY response, body cap, rate limits ---
# Pure-ASGI outer middleware so even 500s (ServerErrorMiddleware) carry
# the headers. CSP is strict: same-origin only, no inline script/style
# (frontend has none), no framing, no objects, forms same-origin.
_CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; "
        "img-src 'self' data:; connect-src 'self'; object-src 'none'; "
        "base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
_MAX_BODY = 256 * 1024  # largest legit payload is ~50 KB


def _secure_cookies():
    return (_PRODUCTION
            or os.getenv("ATHRIX_COOKIE_SECURE", "").strip() == "1")


class _SecurityMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = {k.decode("latin-1").lower(): v.decode("latin-1")
                   for k, v in scope.get("headers", [])}
        path = scope.get("path", "")
        # Body cap before parsing (declared length, then streamed count).
        declared = headers.get("content-length")
        if declared and declared.isdigit() and int(declared) > _MAX_BODY:
            return await self._reject(send, 413, "Request body too large.")
        received = 0
        too_big = False

        async def counting_receive():
            nonlocal received, too_big
            msg = await receive()
            if msg["type"] == "http.request":
                received += len(msg.get("body", b""))
                if received > _MAX_BODY:
                    too_big = True
                    return {"type": "http.disconnect"}
            return msg

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                hs = message.setdefault("headers", [])
                names = {k.decode("latin-1").lower() for k, _ in hs}
                def add(name, value):
                    if name.lower() not in names:
                        hs.append((name.encode(), value.encode()))
                add("Content-Security-Policy", _CSP)
                add("X-Content-Type-Options", "nosniff")
                add("X-Frame-Options", "DENY")
                add("Referrer-Policy", "no-referrer")
                add("Permissions-Policy",
                    "camera=(), microphone=(), geolocation=(), payment=()")
                add("Cross-Origin-Opener-Policy", "same-origin")
                add("Cross-Origin-Resource-Policy", "same-origin")
                if path.startswith("/api/"):
                    add("Cache-Control", "no-store")
                if _secure_cookies() or scope.get("scheme") == "https":
                    add("Strict-Transport-Security",
                        "max-age=31536000; includeSubDomains")
            await send(message)

        await self.app(scope, counting_receive, send_with_headers)
        if too_big:
            pass  # disconnect already signalled; nothing else to send

    async def _reject(self, send, status, detail):
        body = json.dumps({"detail": detail, "error_type": "http",
                           "retryable": False}).encode()
        await send({"type": "http.response.start", "status": status,
                    "headers": [(b"content-type", b"application/json"),
                                (b"content-length",
                                 str(len(body)).encode()),
                                (b"content-security-policy",
                                 _CSP.encode()),
                                (b"x-content-type-options", b"nosniff"),
                                (b"cache-control", b"no-store")]})
        await send({"type": "http.response.body", "body": body})


app.add_middleware(_SecurityMiddleware)

# In-memory token buckets (single-instance local app; documented limit).
# Limits are env-tunable; tests raise them via conftest and security
# tests lower them explicitly.
_RATE = {}
_RATE_LOCK = threading.Lock()


def _rate_limit(key, limit, window):
    now = time.time()
    with _RATE_LOCK:
        hits = [x for x in _RATE.get(key, []) if now - x < window]
        if len(hits) >= limit:
            _RATE[key] = hits
            return False
        hits.append(now)
        _RATE[key] = hits
        if len(_RATE) > 10000:  # bound memory: drop stale buckets
            for k in [k for k, v in _RATE.items()
                      if not v or now - v[-1] >= window]:
                _RATE.pop(k, None)
        return True


def _limit_env(name, default):
    try:
        return max(1, int(os.getenv(name, "") or default))
    except ValueError:
        return default


def _client_ip(request):
    """SEC-10: X-Forwarded-For is honoured ONLY when the operator
    declares a trusted proxy (ATHRIX_TRUSTED_PROXY=1, set only when
    the app is reachable exclusively through that proxy, which must
    overwrite the header). Otherwise the socket peer is used, so
    clients cannot spoof rate-limit identity."""
    if request is not None and os.getenv(
            "ATHRIX_TRUSTED_PROXY", "0").strip() == "1":
        xff = request.headers.get("x-forwarded-for", "")
        if xff:
            return xff.split(",")[0].strip()[:64]
    return (request.client.host
            if request is not None and request.client else "?")


def _check_rate(request, bucket, limit, window=60):
    ip = _client_ip(request)
    if not _rate_limit(f"{bucket}:{ip}", limit, window):
        raise HTTPException(429, "Too many requests. Wait a little "
                                 "and try again.")



# --- SEC-01/SEC-02 central enforcement (P0 audit repairs) ---
_MFA_ENROLMENT_ONLY = {"/api/auth/mfa/status", "/api/auth/mfa/enroll",
                       "/api/auth/mfa/confirm", "/api/auth/logout",
                       "/api/health", "/api/service-status", "/api/config"}
_VIEWER_OWN_MUTATIONS = {"/api/notifications/read", "/api/saved-views",
                         "/api/auth/logout", "/api/auth/change-password",
                         "/api/auth/mfa/enroll", "/api/auth/mfa/confirm",
                         "/api/auth/mfa/disable",
                         "/api/auth/mfa/recovery-codes",
                         "/api/auth/revoke-sessions"}
_PRIVILEGED_ROLES = {"owner", "admin", "lead", "engineering_lead"}
_KNOWN_ROLES = _PRIVILEGED_ROLES | {"member", "viewer"}


def _enforce_session_policy(request):
    """Backend enforcement, not UI hints:
    SEC-01 org MFA-required + not enrolled -> enrolment-only session.
    SEC-02 viewer/unknown role -> read-only (own session/prefs aside);
    member -> no export, Self-Heal recovery, or demo seeding."""
    path = request.url.path
    if not path.startswith("/api/") or path in (
            "/api/auth/signup", "/api/auth/login",
            "/api/auth/mfa/verify", "/api/auth/sso/login",
            "/api/auth/sso/callback", "/api/ingest/alerts"):
        return  # credential-issuing / API-key routes enforce themselves
    auth = request.headers.get("authorization", "")
    token = auth[7:].strip() if auth.lower().startswith("bearer ") \
        else request.cookies.get("projectk_session", "")
    if not token:
        return  # unauthenticated/API-key routes enforce themselves
    try:
        access = store.session_access(token)
    except Exception:
        return  # route will surface the real auth/store error
    if not access:
        return
    if access["org_mfa_required"] and not access["mfa_enabled"] \
            and path not in _MFA_ENROLMENT_ONLY:
        raise HTTPException(
            403, "Your organisation requires MFA. Enrol in MFA "
                 "(Settings) before using ATHRIX.")
    role = access["role"] if access["role"] in _KNOWN_ROLES else "viewer"
    if role == "viewer" and request.method not in ("GET", "HEAD",
                                                    "OPTIONS") \
            and path not in _VIEWER_OWN_MUTATIONS \
            and not path.startswith("/api/sessions/"):
        raise HTTPException(403, "Viewer role is read-only.")
    if role not in _PRIVILEGED_ROLES and (
            path.startswith("/api/export/")
            or path.startswith("/api/customer-trust-report")
            or path in ("/api/selfheal/recover", "/api/seed-demo")):
        raise HTTPException(
            403, "This action requires the owner, admin or lead role.")


@app.middleware("http")
async def correlation_and_logging(request: Request, call_next):
    rid = _request_id(request)
    started = time.perf_counter()
    status = 500
    try:
        if request.url.path.startswith("/api/"):
            _enforce_session_policy(request)
            _check_rate(request, "api",
                        _limit_env("ATHRIX_RATE_API_PER_MIN", 600))
        response = await call_next(request)
        status = response.status_code
        # SEC-09: audit enterprise/platform/demo mutations that the
        # core timeline does not already record.
        if (request.method in ("POST", "PUT", "PATCH", "DELETE")
                and status < 400
                and request.url.path.startswith((
                    "/api/trust", "/api/shadow", "/api/connect",
                    "/api/demo", "/api/governance", "/api/disaster",
                    "/api/game-day", "/api/business-impact",
                    "/api/drift", "/api/router", "/api/global",
                    "/api/memory-governance", "/api/autopilot",
                    "/api/sentinel", "/api/deployment",
                    "/api/quality", "/api/export"))):
            try:
                _auth = request.headers.get("authorization", "")
                _tok = (_auth[7:].strip()
                        if _auth.lower().startswith("bearer ")
                        else request.cookies.get("projectk_session",
                                                 ""))
                if _tok:
                    store.audit_event(
                        _tok, "mutation:" + request.url.path[:80],
                        f"{request.method} {request.url.path} "
                        f"-> {status} request_id={rid}")
            except Exception:
                pass  # audit failure must not break the mutation
        response.headers["X-Request-ID"] = rid
        if status == 401:
            response.headers.setdefault("WWW-Authenticate", "Bearer")
        return response
    except HTTPException as e:
        status = e.status_code
        return JSONResponse(status_code=e.status_code, content={
            "detail": e.detail, "error_type": "http",
            "retryable": e.status_code == 429, "request_id": rid},
            headers={"X-Request-ID": rid})
    finally:
        _request_logger.info(json.dumps({
            "event": "http_request", "method": request.method,
            "path": request.url.path, "status": status,
            "latency_ms": round((time.perf_counter() - started) * 1000, 1),
            "request_id": rid}))

# Process-local recall/reflect/retain session log, per organisation.
# Genuinely tracked, deliberately NOT persistent: it is a session log, and
# it resets when the backend restarts. It is labelled as such in every
# payload; persistent retain history comes from the SQLite timeline and
# memories instead.
_SESSION_ACTIVITY = defaultdict(list)


def _log_activity(org_id, kind, provider=None, result_count=None,
                  incident_id=None, query=None):
    if org_id is None:
        return
    _SESSION_ACTIVITY[org_id].append({
        "kind": kind, "at": now_iso(),
        "provider": getattr(provider, "name", None),
        "is_hindsight": bool(getattr(provider, "is_hindsight", False)),
        "result_count": result_count, "incident_id": incident_id,
        "query_summary": redact(query)[:160] if query else None})
    del _SESSION_ACTIVITY[org_id][:-50]


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="before")
    @classmethod
    def _strip_except_password(cls, data):
        # Strip surrounding whitespace from text fields, but never from
        # passwords: the credential must be exactly what was typed.
        if isinstance(data, dict):
            return {k: (v.strip() if isinstance(v, str)
                        and k != "password" else v)
                    for k, v in data.items()}
        return data


_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _check_password_strength(v):
    if v.lower() in _COMMON_PASSWORDS:
        raise ValueError("password is too common; choose a longer, "
                         "unique passphrase (12+ characters)")
    if len(set(v)) <= 2:
        raise ValueError("password is too repetitive; choose a "
                         "unique passphrase")
    classes = sum(bool(re.search(pat, v)) for pat in
                  (r"[a-z]", r"[A-Z]", r"[0-9]", r"[^A-Za-z0-9]"))
    if classes < 3:
        raise ValueError("password needs at least three of: "
                         "lowercase, uppercase, digits, symbols")
    return v


_COMMON_PASSWORDS = {"password1234", "123456789012", "qwerty123456",
                     "letmein12345", "admin1234567", "projectk1234",
                     "password12345", "1234567890ab"}


class Signup(Body):
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=254)

    @field_validator("email")
    @classmethod
    def _email_shape(cls, v):
        if not _EMAIL_RE.match(v):
            raise ValueError("email must look like name@example.com")
        return v.lower()
    password: str = Field(min_length=12, max_length=200)

    @field_validator("password")
    @classmethod
    def _password_strength(cls, v):
        return _check_password_strength(v)
    org_name: str = Field(min_length=1, max_length=160)
    seed_demo: bool = True  # 78 simulated stories, one bulk seed


class Login(Body):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=200)


class Inject(Body):
    scenario_id: str = Field(max_length=100)
    client_request_id: str | None = Field(default=None, min_length=8, max_length=100)


class CustomIncident(Body):
    service: str = Field(min_length=1, max_length=100)  # = affected component
    title: str = Field(min_length=1, max_length=200)
    symptoms: str = Field(default="", max_length=5000)
    description: str = Field(default="", max_length=5000)
    environment: Literal["production", "staging", "development", "testing",
                         "simulated", "other", "unspecified"] = "unspecified"
    severity: Literal["critical", "high", "medium", "low",
                      "unspecified"] = "unspecified"
    occurred_at: str | None = Field(default=None, max_length=64)
    recent_change: str = Field(default="", max_length=2000)
    logs: list[str] = Field(default=[], max_length=200)
    log_excerpt: str = Field(default="", max_length=20000)
    client_request_id: str | None = Field(default=None, min_length=8, max_length=100)

    @field_validator("logs")
    @classmethod
    def _log_lines(cls, v):
        if any(len(x) > 1000 for x in v):
            raise ValueError("each log line must be at most 1000 characters")
        return v

    @field_validator("occurred_at")
    @classmethod
    def _iso(cls, v):
        if v in (None, ""):
            return None
        try:
            parsed = datetime.fromisoformat(v.replace("Z", "+00:00"))
        except ValueError:
            raise ValueError("occurred_at must be an ISO-8601 date/time, "
                             "e.g. 2026-12-16T10:30:00Z") from None
        from datetime import timedelta, timezone
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        if parsed > datetime.now(timezone.utc) + timedelta(days=1):
            raise ValueError("occurred_at cannot be in the future")
        return v

    @model_validator(mode="after")
    def _need_description(self):
        if not (self.symptoms or self.description):
            raise ValueError("description (or symptoms) is required")
        return self


class Note(Body):
    note: str = Field(min_length=1, max_length=5000)


class Action(Body):
    action_text: str = Field(min_length=1, max_length=2000)
    state: Literal["suggested", "attempted"] = "attempted"
    source: Literal["engineer", "ai_suggestion"] = "engineer"
    human_approved: bool = False


class Attempt(Body):
    human_approved: bool = False


class Outcome(Body):
    fix_attempted: str = Field(min_length=1, max_length=2000)
    # New contract: outcome_state. Legacy outcome (worked/failed/temporary)
    # still accepted and mapped without upgrading (recallops/outcomes.py).
    outcome_state: Literal["verified_successful", "failed",
                           "inconclusive"] | None = None
    outcome: Literal["worked", "failed", "temporary", "inconclusive"] | None = None
    root_cause: str = Field(default="", max_length=5000)
    recurrence: str = Field(default="", max_length=2000)
    evidence: str = Field(default="", max_length=5000)
    engineer_confirmed: bool = False
    human_approved: bool = False  # dangerous-fix approval (separate thing)
    reopen: bool = False  # required to outcome a resolved incident
    action_id: int | str | None = None

    @field_validator("action_id", mode="before")
    @classmethod
    def _action_id_not_bool(cls, v):
        if isinstance(v, bool):
            raise ValueError("action_id must be an id, not a boolean")
        return v
    # Idempotency: same org + incident + id returns the same memory with
    # duplicate:true instead of retaining a noisy second copy.
    client_request_id: str | None = Field(default=None, min_length=8, max_length=100)

    @model_validator(mode="after")
    def _one_outcome(self):
        if not self.outcome_state and not self.outcome:
            raise ValueError("outcome_state is required "
                             "(verified_successful, failed or inconclusive)")
        if (self.outcome_state and self.outcome
                and state_for_raw(self.outcome) != self.outcome_state):
            raise ValueError("outcome and outcome_state disagree")
        return self


class DeployRisk(Body):
    service: str = Field(min_length=1, max_length=100)
    change: str = Field(min_length=1, max_length=2000)


class Recall(Body):
    query: str = Field(min_length=1, max_length=2000)
    service: str | None = Field(default=None, max_length=100)
    limit: int = Field(default=8, ge=1, le=12)


class Reflect(Body):
    query: str = Field(
        default="What recurring incident patterns should an on-call "
                "engineer know?", min_length=1, max_length=2000)


# ---- one error shape: {detail, error_type, retryable, ...} ----

@app.exception_handler(StoreError)
async def store_error(request: Request, exc: StoreError):
    return JSONResponse(status_code=exc.status, content={
        "detail": str(exc), "error_type": "data_store", "retryable": exc.retryable,
        "data_mode": store.mode, "request_id": _request_id(request)})


@app.exception_handler(MemoryUnavailable)
async def memory_error(request: Request, exc: MemoryUnavailable):
    return JSONResponse(status_code=502, content={
        "detail": str(exc), "error_type": "memory_unavailable",
        "operation": exc.operation, "retryable": exc.retryable,
        "hint": "Memory provider problem — no answer was invented.",
        "request_id": _request_id(request)})


from starlette.exceptions import HTTPException as StarletteHTTPException


@app.exception_handler(StarletteHTTPException)
async def starlette_http_error(request: Request,
                               exc: StarletteHTTPException):
    # Routing-level 404/405 get the same one error shape as the rest.
    return JSONResponse(status_code=exc.status_code, content={
        "detail": exc.detail if isinstance(exc.detail, str) else "Error",
        "error_type": "http",
        "retryable": exc.status_code in (429, 502, 503),
        "request_id": _request_id(request)})


@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException):
    return JSONResponse(status_code=exc.status_code, content={
        "detail": exc.detail, "error_type": "http",
        "retryable": exc.status_code in (429, 502, 503),
        "request_id": _request_id(request)})


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    # Field + message only: never echo submitted input (may hold secrets).
    return JSONResponse(status_code=422, content={
        "detail": "Validation failed — check the highlighted fields.",
        "error_type": "validation", "retryable": False,
        "request_id": _request_id(request),
        "errors": [{"field": ".".join(str(p) for p in e["loc"]
                                      if p != "body") or "body",
                    "message": e["msg"], "type": e["type"]}
                   for e in exc.errors()]})


@app.exception_handler(Exception)
async def unhandled_error(request: Request, exc: Exception):
    # No exception text (may hold payloads); the request_id is the handle.
    rid = _request_id(request)
    return JSONResponse(status_code=500, headers={"X-Request-ID": rid},
                        content={"detail": "Unexpected backend error. "
                                 "Nothing was invented; quote the "
                                 "request_id when reporting it.",
                                 "error_type": "internal", "retryable": False,
                                 "request_id": rid})


SESSION_COOKIE = "projectk_session"
CSRF_COOKIE = "projectk_csrf"


def _browser_client(request):
    if request is None:
        return False
    if request.headers.get("x-athrix-client", "").lower() == "api":
        return False
    return "Mozilla/" in request.headers.get("user-agent", "")


def _strip_token_for_browser(result, request):
    """SEC-08: browser sessions are cookie-only (HttpOnly); JSON must
    not carry a usable bearer token. Explicit API clients
    (X-ATHRIX-Client: api or non-browser UA) keep the bearer flow."""
    if _browser_client(request) and isinstance(result, dict) \
            and "token" in result:
        result = {k: v for k, v in result.items() if k != "token"}
        result["token_delivery"] = "http_only_cookie"
    return result


def _set_session_cookies(response, token):
    """Browser sessions live in an HttpOnly cookie (JS can never read
    the token, so XSS cannot exfiltrate it) + a readable CSRF cookie
    for double-submit checks. SameSite=Strict; Secure in production /
    ATHRIX_COOKIE_SECURE=1 (local http://127.0.0.1 demo still works).
    JSON token is returned only to non-browser API clients
    (SEC-08); browsers get the cookie only."""
    response.set_cookie(SESSION_COOKIE, token, httponly=True,
                        samesite="strict", secure=_secure_cookies(),
                        path="/", max_age=24 * 60 * 60)
    response.set_cookie(CSRF_COOKIE, secrets.token_urlsafe(32),
                        httponly=False, samesite="strict",
                        secure=_secure_cookies(), path="/",
                        max_age=24 * 60 * 60)


def _clear_session_cookies(response):
    response.delete_cookie(SESSION_COOKIE, path="/",
                           samesite="strict", secure=_secure_cookies())
    response.delete_cookie(CSRF_COOKIE, path="/",
                           samesite="strict", secure=_secure_cookies())


def _token(authorization, request=None):
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    if request is not None:
        cookie_token = request.cookies.get(SESSION_COOKIE)
        if cookie_token:
            # Cookie auth is ambient -> CSRF double-submit on mutations.
            if request.method not in ("GET", "HEAD", "OPTIONS"):
                sent = request.headers.get("x-csrf-token", "")
                expected = request.cookies.get(CSRF_COOKIE, "")
                if not expected or not hmac.compare_digest(sent, expected):
                    raise HTTPException(
                        403, "CSRF check failed. Reload the page and "
                             "try again.")
            return cookie_token
    raise HTTPException(401, "Sign in first.")


def _memory_mode():
    return os.getenv("MEMORY_MODE", "mock").strip().lower()


_SCHEMA_CACHE = {"at": 0.0, "value": None}


def _schema_info_cached():
    now = time.time()
    if _SCHEMA_CACHE["value"] is None or now - _SCHEMA_CACHE["at"] > 60:
        _SCHEMA_CACHE.update(at=now, value=store.schema_info())
    return _SCHEMA_CACHE["value"]


def _service_status():
    """Configured vs verified, honestly. The local SQLite file really is
    checked (an unreadable database is an honest 503); no Hindsight or LLM
    call is made, so nothing remote is claimed verified."""
    store.ping()
    mode, mode_error = validate_memory_config()
    database = _schema_info_cached()
    db_ok = (database.get("integrity") == "ok"
             and database.get("foreign_key_violations") == 0
             and database.get("table_count") == 49)
    return {
        "ok": bool(db_ok and not mode_error),
        "product": "ATHRIX", "codename": "RecallOps",
        "version": VERSION, "data_mode": store.mode, "memory_mode": mode,
        "backend": {"status": "up", "verified": True,
                    "note": "This response itself is the check."},
        "data": {"mode": store.mode, "configured": True, "verified": True,
                 "note": "Real persistent local SQLite database, checked by "
                         "this request. Structured records survive a "
                         "backend restart; it is not a substitute for "
                         "Hindsight memory."},
        "memory": {"mode": mode,
                   "configured": (not mode_error and (
                       mode != "hindsight"
                       or bool(os.getenv("HINDSIGHT_API_KEY"))
                       or os.getenv("HINDSIGHT_BASE_URL", "")
                       .startswith("http://localhost"))),
                   "is_hindsight_mode": mode == "hindsight",
                   "verified": (False if mode_error else
                                True if mode != "hindsight" else None),
                   "error": mode_error,
                   "note": (mode_error or
                            ("Local mock TF-IDF — NOT Hindsight."
                             if mode != "hindsight" else
                             "Hindsight is configured but was NOT probed by "
                             "this request; a successful recall/reflect/"
                             "retain is the verification. "
                             + ("" if os.getenv("HINDSIGHT_API_KEY") else
                                "No HINDSIGHT_API_KEY is set (local "
                                "no-key server assumed).")))},
        "database": database, "ml_pattern_model": _ml_summary(),
        "llm": llm_status()}


@app.get("/api/health")
def health():
    """Cheap liveness: DB schema ping + config validity only. No ML
    training, no integrity scan, no writes — safe unauthenticated."""
    store.ping()
    mode, mode_error = validate_memory_config()
    return {"ok": not mode_error, "product": "ATHRIX",
            "version": VERSION, "data_mode": store.mode,
            "memory_mode": mode, "memory_config_error": mode_error,
            "note": "Liveness only; /api/service-status has detail."}


def _has_valid_session(authorization, request=None):
    """RT-01: True only for a credential that resolves to a real
    session. Mere presence of a Bearer header / session cookie is
    not auth — a forged credential must behave like none."""
    try:
        token = _token(authorization, request)
    except HTTPException:
        return False
    return store.session_access(token) is not None


@app.get("/api/service-status")
def service_status(authorization: str = Header(default=""),
                   request: Request = None):
    """Settings page status. SEC-15: in production the detail
    requires auth; locally (demo) it stays open for the settings
    page. Health remains minimal liveness."""
    if _PRODUCTION and not _has_valid_session(authorization, request):
        raise HTTPException(401, "Sign in first.")
    return _service_status()


@app.get("/api/config")
def config(authorization: str = Header(default=""),
           request: Request = None):
    """Static demo constants ride along so the UI needs no
    scenarios/services round-trips. Data needs no banner: it is real,
    persistent local SQLite. Mock MEMORY still does."""
    banners = []
    _mode, _mode_error = validate_memory_config()
    if _mode_error:
        banners.append("MEMORY CONFIGURATION ERROR — " + _mode_error +
                       " Memory operations will fail honestly until fixed.")
    elif _memory_mode() != "hindsight":
        banners.append("MOCK MEMORY MODE — local TF-IDF recomputed from the stored "
                       "records (simulated stories stay labelled), NOT Hindsight. "
                       "Do not present it as Hindsight.")
    return {"product": "ATHRIX", "codename": "RecallOps",
            "title": "AI-Powered Self-Learning Incident Intelligence Agent",
            "team": TEAM, "version": VERSION, "data_mode": store.mode,
            "memory_mode": _memory_mode(),
            "is_hindsight": _memory_mode() == "hindsight" and not _mode_error,
            "service_status": (_service_status() if not _PRODUCTION
                               or _has_valid_session(authorization, request)
                               else {"detail": "auth required in production"}),
            "llm": llm_status(),
            "outcome_states": OUTCOME_STATES,
            "environments": ENVIRONMENTS, "severities": SEVERITIES,
            "field_limits": LIMITS,
            "banner": " ".join(banners) or None, "simulated_data": True,
            "services": SERVICES, "scenarios": SCENARIOS,
            "deploy_examples": DEPLOY_EXAMPLES,
            "ml_pattern_model": _ml_summary(),
            "design": "formal-classic",
            "sso": {"enabled": _sso.sso_config()["enabled"],
                    "provider_name": _sso.sso_config()["provider_name"]},
            "baseline_label": "Memory-off = generic runbook (not a same-LLM ablation)"}


@app.post("/api/auth/signup")
def signup(body: Signup, request: Request, response: Response):
    """Create the organisation (+ bulk seed if seed_demo)."""
    if os.getenv("ATHRIX_ALLOW_SIGNUP",
                     "0" if _PRODUCTION else "1").strip() == "0":
        raise HTTPException(403, "Sign-up is closed on this deployment. "
                                 "Ask your administrator for an account.")
    _check_rate(request, "signup",
                _limit_env("ATHRIX_RATE_SIGNUP_PER_HOUR", 20), 3600)
    result = store.signup(redact(body.name), body.email, body.password,
                          redact(body.org_name),
                          user_agent=request.headers.get("user-agent"))
    if body.seed_demo and not (_PRODUCTION and os.getenv(
            "ATHRIX_ALLOW_SEED", "0").strip() != "1"):
        try:
            result["seed"] = store.bulk_seed(result["token"], SEED_MEMORIES)
            result["seed_note"] = ("78 simulated stories seeded into local SQLite. "
                                   "Hindsight retain is separate (scripts/seed.py) "
                                   "and is never done live.")
        except StoreError as e:  # account exists; say so honestly
            result["seed"] = None
            result["seed_note"] = f"Account created but demo seed failed: {e}"
    _set_session_cookies(response, result["token"])
    return _strip_token_for_browser(result, request)


_LOGIN_FAILURES = {}
_LOGIN_LOCK = threading.Lock()


@app.post("/api/auth/login")
def login(body: Login, request: Request, response: Response):
    """Throttled with reserved attempts (parallel guesses count too):
    per email+IP, per-email-global and per-IP-global buckets."""
    email = body.email.strip().lower()
    ip = _client_ip(request)
    buckets = [(f"login:{email}:{ip}",
                _limit_env("ATHRIX_RATE_LOGIN_PER_5MIN", 10)),
               (f"login-email:{email}",
                _limit_env("ATHRIX_RATE_LOGIN_EMAIL_PER_5MIN", 20)),
               (f"login-ip:{ip}",
                _limit_env("ATHRIX_RATE_LOGIN_IP_PER_5MIN", 50))]
    now = time.time()
    with _LOGIN_LOCK:
        for key, limit in buckets:
            recent = [x for x in _LOGIN_FAILURES.get(key, [])
                      if now - x < 300]
            _LOGIN_FAILURES[key] = recent
            if len(recent) >= limit:
                raise HTTPException(
                    429, "Too many failed sign-in attempts. Wait a few "
                         "minutes and try again.")
        for key, _ in buckets:  # reserve before the slow PBKDF2 verify
            _LOGIN_FAILURES.setdefault(key, []).append(now)
        if len(_LOGIN_FAILURES) > 10000:
            for k in [k for k, v in _LOGIN_FAILURES.items()
                      if not v or now - v[-1] >= 300]:
                _LOGIN_FAILURES.pop(k, None)
    try:
        result = store.login(body.email, body.password,
                             user_agent=request.headers.get("user-agent"))
    except StoreError as e:
        if e.status == 401:
            # SHIELD: audit the failed sign-in against the account's
            # org + notify at threshold crossings. The response is
            # identical whether or not the account exists.
            try:
                store.record_failed_login(email, ip=ip)
            except Exception as audit_error:  # never mask the 401
                _request_logger.warning(
                    "failed-login audit failed: %s",
                    type(audit_error).__name__)
        raise  # reserved attempts stay counted
    with _LOGIN_LOCK:
        for key, _ in buckets:
            _LOGIN_FAILURES.pop(key, None)
    if result.get("token"):  # absent when MFA challenge is required
        _set_session_cookies(response, result["token"])
    return _strip_token_for_browser(result, request)


@app.post("/api/auth/logout")
def logout(response: Response,
           authorization: str = Header(default=""),
           request: Request = None):
    """Revoke the current session server-side + clear cookies."""
    result = store.logout(_token(authorization, request))
    _clear_session_cookies(response)
    return result


class ChangePassword(Body):
    current_password: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=12, max_length=200)
    mfa_code: str = Field(default="", max_length=64)

    @field_validator("new_password")
    @classmethod
    def _strength(cls, v):
        return _check_password_strength(v)


@app.post("/api/auth/change-password")
def change_password(body: ChangePassword, response: Response,
                    authorization: str = Header(default=""),
                    request: Request = None):
    _check_rate(request, "change-password", 10, 3600)
    result = store.change_password(_token(authorization, request),
                                   body.current_password,
                                   body.new_password,
                                   mfa_code=body.mfa_code)
    _set_session_cookies(response, result["token"])  # rotated
    return _strip_token_for_browser(result, request)


@app.post("/api/auth/revoke-sessions")
def revoke_sessions(response: Response,
                    authorization: str = Header(default=""),
                    request: Request = None):
    result = store.revoke_all_sessions(_token(authorization, request))
    _clear_session_cookies(response)
    return result


class MfaVerify(Body):
    # Empty when the challenge arrived via the HttpOnly SSO cookie.
    challenge_token: str = Field(default="", max_length=200)
    code: str = Field(min_length=6, max_length=64)


class MfaPassword(Body):
    password: str = Field(default="", max_length=200)


class MfaCode(Body):
    code: str = Field(min_length=6, max_length=64)


class MfaPasswordCode(Body):
    password: str = Field(default="", max_length=200)
    code: str = Field(min_length=6, max_length=64)


@app.post("/api/auth/mfa/verify")
def mfa_verify(body: MfaVerify, request: Request, response: Response):
    """Second factor for password/SSO login. Rate-limited; the
    challenge itself also caps attempts and expires in 5 minutes."""
    _check_rate(request, "mfa-verify",
                _limit_env("ATHRIX_RATE_MFA_PER_5MIN", 20), 300)
    challenge = body.challenge_token or request.cookies.get(
        "projectk_mfa_challenge", "")
    if not challenge:
        raise HTTPException(401, "This sign-in attempt has expired. "
                                 "Sign in again.")
    result = store.mfa_verify_login(challenge, body.code)
    _set_session_cookies(response, result["token"])
    response.delete_cookie("projectk_mfa_challenge", path="/",
                           samesite="strict", secure=_secure_cookies())
    return _strip_token_for_browser(result, request)


@app.get("/api/auth/mfa/status")
def mfa_status(authorization: str = Header(default=""),
               request: Request = None):
    return store.mfa_status(_token(authorization, request))


@app.post("/api/auth/mfa/enroll")
def mfa_enroll(body: MfaPassword, request: Request,
               authorization: str = Header(default="")):
    _check_rate(request, "mfa-enroll",
                _limit_env("ATHRIX_RATE_MFA_PER_5MIN", 20), 300)
    return store.mfa_enroll(_token(authorization, request), body.password)


@app.post("/api/auth/mfa/confirm")
def mfa_confirm(body: MfaCode, request: Request,
                authorization: str = Header(default="")):
    _check_rate(request, "mfa-confirm",
                _limit_env("ATHRIX_RATE_MFA_PER_5MIN", 20), 300)
    return store.mfa_confirm(_token(authorization, request), body.code)


@app.post("/api/auth/mfa/disable")
def mfa_disable(body: MfaPasswordCode, request: Request,
                authorization: str = Header(default="")):
    _check_rate(request, "mfa-disable",
                _limit_env("ATHRIX_RATE_MFA_PER_5MIN", 20), 300)
    return store.mfa_disable(_token(authorization, request),
                             body.password, body.code)


@app.post("/api/auth/mfa/recovery-codes")
def mfa_recovery_codes(body: MfaPasswordCode, request: Request,
                       authorization: str = Header(default="")):
    _check_rate(request, "mfa-recovery",
                _limit_env("ATHRIX_RATE_MFA_PER_5MIN", 20), 300)
    return store.mfa_regenerate_recovery(
        _token(authorization, request), body.password, body.code)


@app.get("/api/auth/sso/login")
def sso_login(request: Request):
    cfg = _sso.sso_config()
    if not cfg["enabled"]:
        raise HTTPException(404, "SSO is not configured on this "
                                 "deployment.")
    _check_rate(request, "sso-login",
                _limit_env("ATHRIX_RATE_SSO_PER_5MIN", 30), 300)
    try:
        url, state, nonce, verifier = _sso.begin_login(cfg)
    except _sso.SsoError as e:
        raise HTTPException(e.status, str(e))
    store.sso_begin(state, nonce, verifier)
    resp = RedirectResponse(url, status_code=302)
    resp.set_cookie("projectk_sso_state", state, httponly=True,
                    samesite="lax", secure=_secure_cookies(), path="/",
                    max_age=600)
    return resp


@app.get("/api/auth/sso/callback")
def sso_callback(request: Request, code: str = "", state: str = "",
                 error: str = ""):
    """Browser redirect target registered with the IdP. Errors go back
    to the login page with a generic code (no IdP detail leaked)."""
    cfg = _sso.sso_config()
    if not cfg["enabled"]:
        raise HTTPException(404, "SSO is not configured on this "
                                 "deployment.")
    _check_rate(request, "sso-callback",
                _limit_env("ATHRIX_RATE_SSO_PER_5MIN", 30), 300)
    try:
        cookie_state = request.cookies.get("projectk_sso_state", "")
        if error or not code or not state or not cookie_state or \
                not hmac.compare_digest(cookie_state, state):
            raise _sso.SsoError("SSO sign-in was cancelled or failed.")
        consumed = store.sso_consume_state(state)
        claims = _sso.exchange_code(cfg, code,
                                    consumed["code_verifier"],
                                    consumed["nonce_hash"])
        result = store.sso_login(cfg["issuer"], claims, cfg)
    except (_sso.SsoError, StoreError) as e:
        _request_logger.warning("sso callback failed: %s: %s",
                                type(e).__name__, e)
        return RedirectResponse("/#/login?sso_error=1", status_code=302)
    if result.get("mfa_required"):
        # Hand the challenge via a short-lived HttpOnly cookie; the
        # SPA sends only the code and the server reads the challenge.
        resp = RedirectResponse("/#/login?mfa=1", status_code=302)
        resp.set_cookie("projectk_mfa_challenge",
                        result["challenge_token"], httponly=True,
                        samesite="strict", secure=_secure_cookies(),
                        path="/", max_age=300)
        return resp
    resp = RedirectResponse("/#/", status_code=302)
    _set_session_cookies(resp, result["token"])
    return resp


def _bootstrap(token):
    data = store.bootstrap(token)  # one consolidated read
    for key in ("memories", "incidents", "timeline", "notes", "actions"):
        data.setdefault(key, [])
    return data


@app.get("/api/bootstrap")
def bootstrap(authorization: str = Header(default=""), request: Request = None):
    """One consolidated read: user + org + memories + incidents + notes +
    actions + timeline. Dashboard, history, analytics and Memory Centre
    all reuse this one payload — no per-page data calls."""
    data = _bootstrap(_token(authorization, request))
    org_id = (data.get("organisation") or {}).get("id")
    data["ml_pattern_model"] = _ml_summary(train=True)
    data["observations"] = _observations(data["memories"])
    data["memory_stats"] = {
        "total": len(data["memories"]),
        "arc_count": len({m["arc"] for m in data["memories"]
                          if m.get("arc") and not m["arc"].startswith("noise")}),
        "by_outcome_state": dict(Counter(m.get("outcome_state") or "unknown"
                                         for m in data["memories"])),
        "simulated": sum(1 for m in data["memories"] if m.get("simulated"))}
    data["memory_activity"] = _memory_activity(data, org_id)
    # SEC-16: bound bootstrap lists; full data via paginated APIs.
    _cap = _limit_env("ATHRIX_BOOTSTRAP_CAP", 1000)
    truncated = {}
    for _k in ("memories", "incidents", "timeline", "notes",
               "actions"):
        if isinstance(data.get(_k), list) and len(data[_k]) > _cap:
            truncated[_k] = len(data[_k])
            data[_k] = data[_k][:_cap]
    data["bootstrap_truncated"] = truncated
    data["bootstrap_cap"] = _cap
    return data


def _memory_activity(data, org_id):
    """Only genuinely tracked activity: persistent retains from the
    timeline, plus the labelled process-local session log."""
    retains = [t for t in data["timeline"]
               if t.get("kind") in ("memory_retained", "belief_corrected")]
    session = list(reversed(_SESSION_ACTIVITY.get(org_id, [])))
    return {
        "persistent_retains": retains,
        "session": session,
        "session_counts": dict(Counter(e["kind"] for e in session)),
        "note": "persistent_retains are real timeline events from confirmed "
                "outcomes (the 78 simulated seed stories were bulk-seeded, "
                "not retained live, so they are not listed as activity). "
                "session recall/reflect/retain events are genuinely tracked "
                "but process-local: they reset on backend restart and are "
                "never back-filled or faked."}


def _observations(memories):
    """Locally derived beliefs, labelled NOT Hindsight observations.
    (Real Hindsight observations: provider.observations(); deliberately
    not called on every bootstrap — latency/credits. See docs.)"""
    by_arc = defaultdict(list)
    for m in memories:
        if m.get("arc") and not m["arc"].startswith(("noise", "custom")):
            by_arc[m["arc"]].append(m)
    return {"source": "local-derivation", "is_hindsight": False,
            "label": "Derived from structured outcomes in SQLite — NOT "
                     "Hindsight consolidated observations.",
            "observations": [
                {"arc": arc, "belief": ms[0].get("root_cause"),
                 "evidence_incidents": [m.get("id") for m in ms],
                 "failed_or_temporary": [
                     {"incident": m.get("id"), "fix": m.get("fix_attempted"),
                      "outcome": m.get("outcome"),
                      "outcome_state": m.get("outcome_state")} for m in ms
                     if m.get("outcome") in ("failed", "temporary")],
                 "simulated": True}
                for arc, ms in sorted(by_arc.items())]}


def _missing_evidence(incident, diagnosis):
    """Deterministic gaps only: fields not submitted and checks not yet
    recorded. Never a guessed cause."""
    missing = []
    if not (incident.get("logs") or []):
        missing.append("No log lines were submitted for this incident.")
    if not incident.get("recent_change"):
        missing.append("No recent change / deploy information was submitted.")
    if not incident.get("occurred_at"):
        missing.append("No occurred-at time was submitted.")
    for key in ("environment", "severity"):
        if incident.get(key) in (None, "", "unspecified"):
            missing.append(f"{key.capitalize()} was not specified.")
    missing.append("The first-check result has not been recorded yet.")
    missing.append("No engineer-verified cause or outcome exists for this "
                   "incident yet.")
    if not diagnosis.get("has_relevant_history"):
        missing.append("No relevant prior memory met the evidence threshold.")
    return missing


def _why_relevant(diagnosis):
    """From the actual retrieved evidence, or plainly no relevant history."""
    evidence = diagnosis.get("evidence", [])
    retrieval = diagnosis.get("retrieval", {})
    if not diagnosis.get("has_relevant_history") or not evidence:
        return ("no relevant history: retrieval stayed below the transparent "
                f"evidence threshold (best arc evidence "
                f"{retrieval.get('best_arc_evidence')} vs "
                f"{retrieval.get('evidence_threshold')}, top score "
                f"{retrieval.get('best_top_score')} vs "
                f"{retrieval.get('min_top_score')}), so this is a generic "
                "investigation lead, not a memory-backed one.")
    cited = ", ".join(f"{m['incident']} ({m.get('outcome_state')}, "
                      f"score {m.get('score')})" for m in evidence)
    return (f"Retrieval returned {len(evidence)} memor"
            f"{'y' if len(evidence) == 1 else 'ies'} for arc "
            f"{diagnosis.get('arc')} — {cited} — with arc evidence "
            f"{retrieval.get('best_arc_evidence')} at or above the "
            f"{retrieval.get('evidence_threshold')} threshold. A lead to "
            "check against current evidence, not proof of the same cause.")


def _analysis(incident, diagnosis):
    """Facts vs hypotheses vs suggestions (PDF Sections 2/5), mapped only
    from what the engineer submitted and what retrieval actually returned.
    The deterministic summary is never claimed as AI-generated; the
    optional, disabled-by-default LLM layer (recallops/llm.py) rides
    separately as ``llm`` and can only add validated leads."""
    logs = incident.get("logs") or []
    facts = [{"label": k, "value": incident.get(k),
              "source": "engineer_submitted"}
             for k in ("service", "title", "environment", "severity",
                       "occurred_at", "recent_change")
             if incident.get(k) not in (None, "", "unspecified")]
    facts.append({"label": "symptoms", "value": incident.get("symptoms"),
                  "source": "engineer_submitted"})
    signals = {"log_lines": len(logs),
               "error_lines": sum(1 for x in logs if "ERROR" in x.upper()),
               "warning_lines": sum(1 for x in logs
                                    if re.search(r"\bWARN", x.upper())),
               "recent_change_reported": bool(incident.get("recent_change")),
               "source": "local-structuring of submitted text (no LLM)"}
    missing = _missing_evidence(incident, diagnosis)
    retrieval = diagnosis.get("retrieval", {})

    def hypothesis(h):
        meets = (h.get("evidence_score", 0)
                 >= retrieval.get("evidence_threshold", 1)
                 and h.get("top_score", 0) >= retrieval.get("min_top_score", 1))
        ids = ", ".join(str(x) for x in h.get("supporting_incidents") or [])
        return {"possible_cause": h.get("root_cause"), "arc": h.get("arc"),
                "evidence_score": h.get("evidence_score"),
                "top_score": h.get("top_score"),
                "supporting_incidents": h.get("supporting_incidents"),
                "has_worked_fix": h.get("has_worked_fix"),
                "meets_evidence_threshold": meets,
                "why_relevant": (
                    f"Retrieved supporting memories {ids} (arc evidence "
                    f"{h.get('evidence_score')}, top score "
                    f"{h.get('top_score')})"
                    + (" meeting the evidence threshold." if meets else
                       " — below the evidence threshold, so not presented "
                       "as a memory-backed lead.")),
                "missing_evidence": missing,
                "status": "hypothesis — needs verification, not a "
                          "confirmed root cause"}

    return {
        "summary": (f"{incident.get('title')} on {incident.get('service')}: "
                    f"{(incident.get('symptoms') or '')[:300]}"),
        "summary_source": "local-structuring (deterministic; no LLM used "
                          "for this summary — not an AI-generated summary; "
                          "optional LLM leads, if enabled, are separate in "
                          "analysis.llm)",
        "observed_facts": facts, "extracted_signals": signals,
        "has_relevant_history": diagnosis["has_relevant_history"],
        "hypotheses": [hypothesis(h) for h in diagnosis.get("hypotheses", [])],
        "suggestions": [{"action_text": diagnosis["recommended_fix"],
                         "kind": "investigation_lead",
                         "state": "suggested", "state_label": "Suggested",
                         "first_check": diagnosis.get("first_check"),
                         "why_relevant": _why_relevant(diagnosis),
                         "missing_evidence": missing,
                         "supporting_incidents": [m["incident"] for m in
                                                  diagnosis.get("evidence", [])],
                         "auto_execute": False,
                         "guardrail": diagnosis.get("guardrail"),
                         "note": "Investigation lead only — not attempted, "
                                 "not a confirmed fix, never auto-executed; "
                                 "an engineer approves and verifies."}],
        "do_not_do": diagnosis.get("do_not_do", []),
        "recalled_memories": diagnosis.get("evidence", []),
        "confidence": diagnosis.get("confidence"),
        "confidence_reasons": diagnosis.get("confidence_reasons"),
        "retrieval": diagnosis.get("retrieval"),
        "reflect": diagnosis.get("reflect"),
        "reflect_error": diagnosis.get("reflect_error"),
        # Disabled by default; failures degrade here, never into the
        # deterministic fields above.
        "llm": reason_about(incident, diagnosis.get("evidence", []))}


def _close_provider(provider):
    """Release provider resources (Hindsight client + worker thread;
    mock close is a no-op) after an operation. Providers are created per
    request here, so every call site closes in a finally block. Cleanup
    is bounded and never masks the operation's result or error: a
    failure is logged by type only, with no payload or secret."""
    try:
        if provider.close(timeout=2.0) is False:
            _request_logger.warning(
                "memory provider cleanup did not complete promptly")
    except Exception as e:  # noqa: BLE001 - cleanup must not mask results
        _request_logger.warning("memory provider cleanup failed: %s",
                                type(e).__name__)


def _shield_flags_for_incident(incident):
    """Prompt-injection flags over untrusted incident fields.
    Flagged text is stripped from recall/reflect/LLM context by
    agent.query_text / llm._evidence; it is never executed."""
    return scan_fields({
        "title": incident.get("title"),
        "symptoms": incident.get("symptoms"),
        "description": incident.get("description"),
        "recent_change": incident.get("recent_change"),
        "logs": incident.get("logs") or []})


def _audit_shield_flags(token, flags, source):
    if not flags:
        return
    try:
        store.audit_and_notify(
            token, "shield_prompt_injection",
            f"{source}: " + ", ".join(
                f"{f['pattern']} in {f['field']}" for f in flags))
    except Exception as e:  # audit must not break intake
        _request_logger.warning("shield audit failed: %s",
                                type(e).__name__)


def _diagnose(incident, memories, org_id):
    # Never recall this incident's own retained outcome back at itself.
    pool = [m for m in memories
            if str(m.get("source_incident_id")) != str(incident.get("id"))]
    provider = get_provider(pool, org_id)
    args = (incident["service"], incident["symptoms"],
            incident.get("recent_change", ""), incident.get("logs") or [])
    try:
        _provider_guard(provider)
        diagnosis = diagnose_with_memory(*args, provider=provider)
        _record_provider(provider, True)
        _log_activity(org_id, "recall", provider,
                      result_count=len(diagnosis.get("evidence", [])),
                      incident_id=incident.get("id"),
                      query=f"{incident['service']}: {incident['title']}")
    except MemoryUnavailable:
        _record_provider(provider, False)
        raise
    finally:
        _close_provider(provider)
    return diagnosis, {"memory_off": diagnose_without_memory(*args),
                       "ml_pattern_model": _ml_summary(),
            "design": "formal-classic",
            "sso": {"enabled": _sso.sso_config()["enabled"],
                    "provider_name": _sso.sso_config()["provider_name"]},
            "baseline_label": "Memory-off is a generic runbook "
                                         "baseline, not the same LLM without memory."}


def _faster_fix(token, incident):
    """Best confirmed runbook for this service, with an honest
    time-saved estimate (avg runbook minutes vs baseline) when real
    run data exists; otherwise the starter suggestion, untested."""
    try:
        recs = store.runbook_recommendations(token,
                                             service=incident["service"])
    except Exception:  # advisory only; never break incident creation
        return None
    if not recs:
        return None
    rec = recs[0]
    return {**rec, "auto_execute": False,
            "note": "Suggestion only — an engineer decides, applies and "
                    "verifies. Time saved is an estimate from confirmed "
                    "runbook runs, not a guarantee."}


def _create_and_diagnose(token, incident):
    """One transaction: create returns the org's memories too, so
    diagnosis + memory-off compare need no further data calls."""
    timeline = {"kind": "incident",
                "title": f"Incident created: {incident['title']}",
                "detail": incident["service"], "event_at": now_iso()}
    mode, mode_error = validate_memory_config()
    if mode_error:
        raise MemoryUnavailable(mode_error, operation="config")
    incident = {**incident, "payload_hash": payload_hash({
        k: incident.get(k) for k in
        ("scenario_id", "service", "title", "symptoms", "description",
         "environment", "severity", "occurred_at", "recent_change",
         "logs")})}
    started = time.perf_counter()
    shield_flags = _shield_flags_for_incident(incident)
    data = store.create_incident(token, incident, timeline)
    inc = data["incident"]
    if shield_flags and not data.get("duplicate"):
        _audit_shield_flags(token, shield_flags,
                            f"incident {inc.get('id')} create")
    try:
        diagnosis, compare = _diagnose(inc, data["memories"],
                                       data.get("organisation_id"))
    except MemoryUnavailable as e:
        # The incident IS saved; say so and hand it back instead of a
        # bare 502 that strands the user / invites a duplicate.
        return {"incident": inc, "duplicate": bool(data.get("duplicate")),
                "timeline_event": data.get("timeline_event"),
                "diagnosis": None, "analysis": None,
                "diagnosis_error": {
                    "detail": str(e), "error_type": "memory_unavailable",
                    "retryable": e.retryable,
                    "note": "Incident saved. Memory diagnosis failed; "
                            "open the incident and retry analysis."},
                "shield_flags": shield_flags,
                "compare": {"ml_pattern_model": _ml_summary(train=True)}}
    analysis = _analysis(inc, diagnosis)
    analysis["ml_pattern"] = _ml_for_incident(token, inc)
    # Production-down speed: how fast the first suggestion arrived,
    # plus the fastest proven runbook for this service if one exists.
    elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
    analysis["time_to_suggestion_ms"] = elapsed_ms
    analysis["faster_fix"] = _faster_fix(token, inc)
    analysis["shield_flags"] = shield_flags
    return {"incident": inc, "duplicate": bool(data.get("duplicate")),
            "timeline_event": data.get("timeline_event"),
            "diagnosis": diagnosis, "analysis": analysis,
            "shield_flags": shield_flags,
            "time_to_suggestion_ms": elapsed_ms,
            "faster_fix": analysis["faster_fix"],
            "compare": compare}


@app.post("/api/incidents/inject")
def inject(body: Inject, authorization: str = Header(default=""), request: Request = None):
    token = _token(authorization, request)  # auth before scenario lookup
    s = next((x for x in SCENARIOS if x["id"] == body.scenario_id), None)
    if not s:
        raise HTTPException(404, "Unknown scenario")
    now = now_iso()
    return _create_and_diagnose(token, {
        "scenario_id": s["id"], "arc": s["arc"] or "", "service": s["service"],
        "title": s["title"], "symptoms": s["symptoms"],
        "description": s["symptoms"], "environment": "simulated",
        "severity": "unspecified", "occurred_at": now,
        "client_request_id": body.client_request_id,
        "recent_change": s["recent_change"], "logs": s["logs"],
        "status": "open", "created_at_text": now, "updated_at_text": now})


@app.post("/api/incidents")
def custom(body: CustomIncident, authorization: str = Header(default=""), request: Request = None):
    symptoms = redact(body.symptoms or body.description)
    logs = list(body.logs) + [x for x in body.log_excerpt.splitlines() if x.strip()]
    if len(logs) > 200 or any(len(x) > 1000 for x in logs):
        raise HTTPException(422, "Logs: at most 200 lines of 1000 characters.")
    now = now_iso()
    return _create_and_diagnose(_token(authorization, request), {
        "scenario_id": "custom", "arc": "", "service": redact(body.service),
        "title": redact(body.title), "symptoms": symptoms,
        "description": redact(body.description or body.symptoms),
        "environment": body.environment, "severity": body.severity,
        "occurred_at": body.occurred_at,
        "client_request_id": body.client_request_id,
        "recent_change": redact(body.recent_change),
        "logs": redact_all(logs), "status": "open",
        "created_at_text": now, "updated_at_text": now})


def _find_incident(data, incident_id):
    inc = next((i for i in data["incidents"]
                if str(i.get("id")) == str(incident_id)), None)
    if not inc:  # bootstrap is org-scoped, so this is also the tenant line
        raise HTTPException(404, "Incident not found in your organisation.")
    return inc


def _incident_bundle(data, inc):
    same = lambda rows: [r for r in rows  # noqa: E731
                         if str(r.get("incident_id")) == str(inc["id"])]
    return {"incident": inc, "notes": same(data["notes"]),
            "actions": same(data["actions"]),
            "timeline": same(data["timeline"]),
            "retained_memories": [m for m in data["memories"]
                                  if str(m.get("source_incident_id"))
                                  == str(inc["id"])]}


@app.get("/api/incidents/{incident_id}")
def incident_detail(incident_id: str, authorization: str = Header(default=""), request: Request = None):
    """One bootstrap read; no memory call. Prefer reusing an already-loaded
    bootstrap in the UI and calling /analysis only when analysis is wanted."""
    data = _bootstrap(_token(authorization, request))
    return _incident_bundle(data, _find_incident(data, incident_id))


@app.post("/api/incidents/{incident_id}/analysis")
def incident_analysis(incident_id: str,
                      authorization: str = Header(default=""), request: Request = None):
    """Diagnosis on demand for an existing incident: one bootstrap read,
    then recall+reflect through the backend provider."""
    _check_rate(request, "analysis", _limit_env("ATHRIX_RATE_MEMORY_PER_MIN", 60))
    started = time.perf_counter()
    token = _token(authorization, request)
    data = _bootstrap(token)
    inc = _find_incident(data, incident_id)
    org_id = (data.get("organisation") or {}).get("id")
    diagnosis, compare = _diagnose(inc, data["memories"], org_id)
    analysis = _analysis(inc, diagnosis)
    analysis["ml_pattern"] = _ml_for_incident(token, inc)
    elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
    analysis["time_to_suggestion_ms"] = elapsed_ms
    analysis["faster_fix"] = _faster_fix(token, inc)
    analysis["shield_flags"] = _shield_flags_for_incident(inc)
    return {**_incident_bundle(data, inc), "diagnosis": diagnosis,
            "analysis": analysis, "compare": compare,
            "shield_flags": analysis["shield_flags"],
            "time_to_suggestion_ms": elapsed_ms,
            "faster_fix": analysis["faster_fix"]}


@app.post("/api/incidents/{incident_id}/notes")
def add_note(incident_id: str, body: Note,
             authorization: str = Header(default=""), request: Request = None):
    """One transaction (note + timeline + audit + incident updated_at)."""
    return store.add_note(_token(authorization, request), incident_id,
                          {"note": redact(body.note),
                           "created_at_text": now_iso()})


@app.post("/api/incidents/{incident_id}/actions")
def add_action(incident_id: str, body: Action,
               authorization: str = Header(default=""), request: Request = None):
    """Suggested or Attempted only — confirmed states go through /outcome.
    Never retained. One transaction."""
    dangers = check_dangerous(body.action_text)
    if dangers and body.state == "attempted" and not body.human_approved:
        raise HTTPException(400, "This action involves " + ", ".join(dangers) +
                            ". Explicit human approval is required to record "
                            "an attempt.")
    result = store.add_action(_token(authorization, request), incident_id, {
        "action_text": redact(body.action_text), "state": body.state,
        "source": body.source, "dangerous": bool(dangers),
        "created_at_text": now_iso()})
    return {**result, "retained": False,
            "guardrail": {"dangerous": bool(dangers), "dangers": dangers,
                          "auto_execute": False,
                          "human_approved": body.human_approved}}


@app.post("/api/incidents/{incident_id}/actions/{action_id}/attempted")
def attempt_action(incident_id: str, action_id: str,
                   body: Attempt | None = None,
                   authorization: str = Header(default=""), request: Request = None):
    """Suggested -> Attempted only (409 otherwise). One transaction."""
    result = store.attempt_action(
        _token(authorization, request), incident_id, action_id,
        {"human_approved": bool(body and body.human_approved),
         "attempted_at": now_iso()})
    return {**result, "retained": False}


@app.post("/api/incidents/{incident_id}/outcome")
def outcome(incident_id: str, body: Outcome,
            authorization: str = Header(default=""), request: Request = None):
    """Engineer-confirmed outcome ONLY (verified_successful / failed /
    inconclusive). One SQLite transaction (memory + action + status +
    timeline + audit), then Hindsight retain server-side if real.

    PDF 10D interpretation (docs/API_CONTRACT.md): "verified" = an
    engineer-confirmed outcome record. Failed/inconclusive are retained
    as labelled confirmed history (PDF 5: preserve them); only
    verified_successful means success. Suggested/attempted never retain.
    """
    dangers = check_dangerous(body.fix_attempted)
    if dangers and not body.human_approved:
        raise HTTPException(400, "This fix involves " + ", ".join(dangers) +
                            ". Tick human approval to record it.")
    state = body.outcome_state or state_for_raw(body.outcome)
    assert state in CONFIRMED_STATES
    if not body.engineer_confirmed:
        raise HTTPException(
            422, "engineer_confirmed=true is required: only an engineer can "
                 "confirm an outcome. Suggestions and attempts are recorded "
                 "via /actions and are never auto-converted.")
    if state == "verified_successful" and not body.evidence.strip():
        raise HTTPException(
            422, "Verified successful requires evidence / a verification "
                 "note (what you checked, and the result).")
    mode, mode_error = validate_memory_config()
    if mode_error:
        raise MemoryUnavailable(mode_error, operation="config")
    raw = body.outcome or STATE_TO_RAW[state]
    key = f"INC-{uuid.uuid4().hex[:16].upper()}"
    now = now_iso()
    token = _token(authorization, request)
    data = store.record_outcome(token, incident_id, {
        "memory_key": key, "fix_attempted": redact(body.fix_attempted),
        "outcome": raw, "outcome_state": state,
        "root_cause": redact(body.root_cause),
        "recurrence": redact(body.recurrence),
        "evidence": redact(body.evidence), "action_id": body.action_id,
        "reopen": body.reopen,
        "payload_hash": payload_hash({
            "fix": redact(body.fix_attempted), "state": state, "raw": raw,
            "root_cause": redact(body.root_cause),
            "evidence": redact(body.evidence),
            "action_id": str(body.action_id)}),
        "client_request_id": body.client_request_id,
        "dangerous": bool(dangers), "confirmed_at": now,
        "human_approved": body.human_approved, "occurred_at": now,
        "timeline_kind": ("memory_retained" if state == "verified_successful"
                          else "belief_corrected"),
        "timeline_detail": f"{key}: {redact(body.fix_attempted)} -> "
                           f"{label_for(state)} (raw: {raw}). "
                           f"Evidence: {redact(body.evidence) or 'none recorded'}"})
    memory = data["memory"]
    provider = get_provider([memory], data.get("organisation_id"))
    queued = None
    try:
        try:
            _provider_guard(provider)
            retain = provider.retain(memory)
            _record_provider(provider, True)
        except MemoryUnavailable as e:
            _record_provider(provider, False)
            # Graceful degradation: the confirmed outcome is already
            # saved locally; queue the retain in the outbox instead of
            # losing it or failing the whole request. Honestly flagged
            # queued/not-retained until POST /api/outbox/retry succeeds.
            queued = store.enqueue_outbox(
                token, "retain", {"memory": memory},
                memory_key=memory.get("id"))
            retain = {"retained": None, "queued": True,
                      "outbox_id": queued["id"],
                      "provider": getattr(provider, "name", None),
                      "is_hindsight": bool(
                          getattr(provider, "is_hindsight", False)),
                      "error": str(e),
                      "note": "Outcome saved locally; memory retain "
                              "queued in the outbox for retry. Not yet "
                              "retained by the memory provider."}
        else:
            _log_activity(data.get("organisation_id"), "retain", provider,
                          result_count=1, incident_id=incident_id)
    finally:
        _close_provider(provider)
    # A duplicate retry re-runs retain deliberately: the stable
    # document_id makes it an upsert (and recovers a retain that failed
    # after the first data write), never a second memory.
    return {**data, "duplicate": bool(data.get("duplicate")),
            "retain": retain, "retained": queued is None,
            "queued": queued is not None,
            "outbox_id": queued["id"] if queued else None,
            "guardrail": {"dangerous": bool(dangers), "dangers": dangers,
                          "human_approved": body.human_approved}}


@app.post("/api/memory/recall")
def memory_recall(body: Recall, authorization: str = Header(default=""), request: Request = None):
    """Memory Centre recall: one bootstrap read + provider recall. Ranked
    candidates with actual score components — not all are relevant, and
    no relevance narrative is invented."""
    _check_rate(request, "recall", _limit_env("ATHRIX_RATE_MEMORY_PER_MIN", 60))
    data = _bootstrap(_token(authorization, request))
    org_id = (data.get("organisation") or {}).get("id")
    provider = get_provider(data["memories"], org_id)
    try:
        shield_flags = scan_fields({"query": body.query})
        query = strip_prompt_injection(redact(body.query))
        _provider_guard(provider)
        hits = provider.recall(query, service=body.service, limit=body.limit)
        _record_provider(provider, True)
        _log_activity(org_id, "recall", provider, result_count=len(hits),
                      query=query)
        return {**_memory_recall_payload(body, query, provider, data,
                                         hits),
                "shield_flags": shield_flags}
    except MemoryUnavailable:
        _record_provider(provider, False)
        raise
    finally:
        _close_provider(provider)


def _memory_recall_payload(body, query, provider, data, hits):
    return {"query": query, "service": redact(body.service or "") or None,
            "provider": provider.name, "is_hindsight": provider.is_hindsight,
            "label": ("Hindsight recall" if provider.is_hindsight else
                      "Mock recall (local TF-IDF) — NOT Hindsight"),
            "memories_in_bank": len(data["memories"]),
            "unmapped_results": getattr(provider, "last_unmapped_count", 0),
            "thresholds": {"evidence_threshold": provider.evidence_threshold,
                           "min_top_score": provider.min_top_score,
                           "note": "Diagnosis relevance is an aggregate arc "
                                   "threshold (see diagnosis.retrieval); this "
                                   "list is the provider's raw ranking."},
            "results": [{**r, "meets_min_top_score":
                         r["score"] >= provider.min_top_score}
                        for r in evidence_payload(hits)]}


def _observed_patterns(memories):
    """Local counts with full traceability: every arc lists its source
    memory ids and source incident ids. Repeated (>=2) and non-repeated
    arcs are both reported; seed noise arcs are excluded as before."""
    by_arc = defaultdict(list)
    for m in memories:
        if m.get("arc") and not m["arc"].startswith("noise"):
            by_arc[m["arc"]].append(m)

    def entry(arc, ms):
        return {"arc": arc, "memories": len(ms),
                "source_memory_ids": [m.get("id") for m in ms],
                "source_incident_ids": [m["source_incident_id"] for m in ms
                                        if m.get("source_incident_id") is not None],
                "outcome_states": dict(Counter(
                    m.get("outcome_state") or "unknown" for m in ms))}

    entries = [entry(a, ms) for a, ms in
               sorted(by_arc.items(), key=lambda kv: (-len(kv[1]), kv[0]))]
    return {
        "source": "local-derivation from stored memories (counts only, "
                  "NOT Hindsight, not causation)",
        "recurring_arcs": [e for e in entries if e["memories"] >= 2],
        "non_repeated_arcs": [e for e in entries if e["memories"] == 1],
        "by_service": dict(Counter(m.get("service") or "unknown" for m in memories)),
        "by_outcome_state": dict(Counter(m.get("outcome_state") or "unknown"
                                         for m in memories)),
        "by_raw_outcome": dict(Counter(m.get("outcome") or "unknown" for m in memories))}


@app.post("/api/memory/reflect")
def memory_reflect(body: Reflect, authorization: str = Header(default=""), request: Request = None):
    """Memory Centre reflect: one bootstrap read + provider recall/reflect.
    Observed patterns are counts derived from stored memories (labelled);
    the provider text is the interpretation, never parsed into fake facts."""
    _check_rate(request, "reflect", _limit_env("ATHRIX_RATE_MEMORY_PER_MIN", 60))
    data = _bootstrap(_token(authorization, request))
    org_id = (data.get("organisation") or {}).get("id")
    memories = data["memories"]
    provider = get_provider(memories, org_id)
    try:
        shield_flags = scan_fields({"query": body.query})
        query = strip_prompt_injection(redact(body.query))
        _provider_guard(provider)
        hits = provider.recall(query, limit=12) if memories else []
        reflection = provider.reflect(query, hits, mode="patterns")
        _record_provider(provider, True)
        _log_activity(org_id, "reflect", provider,
                      result_count=len(reflection.get("based_on", [])),
                      query=query)
        return {
            "query": query, "provider": provider.name,
            "shield_flags": shield_flags,
            "is_hindsight": provider.is_hindsight,
            "memories_in_bank": len(memories),
            "simulated_memories": sum(1 for m in memories if m.get("simulated")),
            "observed_patterns": _observed_patterns(memories),
            "interpretation": {
                "text": redact(reflection.get("text", "")),
                "source": reflection.get("source"),
                "is_hindsight": reflection.get("is_hindsight"),
                "label": reflection.get("label"),
                "based_on": reflection.get("based_on", []),
                "note": ("Provider free text, returned as-is; an interpretation, "
                         "not verified fact." if provider.is_hindsight else
                         "Mock mode does not synthesise an interpretation — the "
                         "text only lists what local retrieval returned.")}}
    except MemoryUnavailable:
        _record_provider(provider, False)
        raise
    finally:
        _close_provider(provider)


@app.post("/api/deploys/risk-check")
def deploy_risk(body: DeployRisk, authorization: str = Header(default=""), request: Request = None):
    _check_rate(request, "deploy-risk", _limit_env("ATHRIX_RATE_MEMORY_PER_MIN", 60))
    data = _bootstrap(_token(authorization, request))
    org_id = (data.get("organisation") or {}).get("id")
    provider = get_provider(data["memories"], org_id)
    try:
        shield_flags = scan_fields({"change": body.change})
        _provider_guard(provider)
        result = deploy_risk_check(
            redact(body.service),
            strip_prompt_injection(redact(body.change)),
            provider=provider)
        _record_provider(provider, True)
        _log_activity(org_id, "recall", provider,
                      result_count=len(result.get("evidence", [])),
                      query=f"deploy risk: {redact(body.service)}")
        return {**result, "shield_flags": shield_flags}
    except MemoryUnavailable:
        _record_provider(provider, False)
        raise
    finally:
        _close_provider(provider)


@app.get("/api/benchmark")
def benchmark(authorization: str = Header(default=""), request: Request = None):
    """26 cases, one bootstrap read. (Hindsight mode still makes recall
    calls to Hindsight per case.)"""
    _check_rate(request, "benchmark", _limit_env("ATHRIX_RATE_BENCHMARK_PER_MIN", 6))
    data = _bootstrap(_token(authorization, request))
    provider = get_provider(data["memories"],
                            (data.get("organisation") or {}).get("id"))
    try:
        return run_benchmark(provider, data["memories"])
    finally:
        _close_provider(provider)


def _redact_signals(signals):
    if isinstance(signals, dict):
        return {redact(k): redact(str(v)) for k, v in signals.items()}
    if isinstance(signals, list):
        return redact_all(signals)
    if isinstance(signals, str):
        return redact(signals)
    return signals


class MlPredict(Body):
    text: str = Field(min_length=1, max_length=5000)
    proposed_fix: str = Field(default="", max_length=2000)
    signals: list[str] | dict[str, str | int | float | bool] | str | None = Field(
        default=None, max_length=50)

    @field_validator("signals")
    @classmethod
    def _signals_bounded(cls, v):
        if isinstance(v, dict) and any(
                len(k) > 100 or len(str(x)) > 500 for k, x in v.items()):
            raise ValueError("signals keys/values are too long")
        if isinstance(v, list) and any(len(x) > 500 for x in v):
            raise ValueError("each signal must be at most 500 characters")
        if isinstance(v, str) and len(v) > 5000:
            raise ValueError("signals text is too long")
        return v


@app.get("/api/ml/model")
def ml_model(authorization: str = Header(default=""), request: Request = None):
    """Pattern-model metadata + held-out synthetic metrics (auth)."""
    store.me(_token(authorization, request))
    model, record = _ensure_ml_model()
    return {"model": {k: record.get(k) for k in
                      ("id", "model_key", "version", "algorithm", "trained_at",
                       "training_examples", "vocabulary_size", "categories",
                       "data_note")},
            "metrics": record.get("metrics"),
            "advisory_only": True,
            "note": "Synthetic pattern training, distinct from seed stories "
                    "and benchmark cases. Not Hindsight memory."}


@app.post("/api/ml/predict")
def ml_predict(body: MlPredict, authorization: str = Header(default=""), request: Request = None):
    store.me(_token(authorization, request))
    model, record = _ensure_ml_model()
    prediction = model.predict(redact(body.text), signals=_redact_signals(body.signals),
                               proposed_fix=redact(body.proposed_fix) or None)
    return {**prediction, "model_version": ML_MODEL_VERSION,
            "advisory_only": True, "auto_execute": False}


@app.get("/api/incidents")
def incidents_page(limit: int = Query(default=50, ge=1, le=200),
                   offset: int = Query(default=0, ge=0, le=100000),
                   status: Literal["open", "resolved"] | None = None,
                   q: str | None = Query(default=None, max_length=200),
                   service: str | None = Query(default=None, max_length=100),
                   severity: Literal["critical", "high", "medium", "low",
                                     "unspecified"] | None = None,
                   workflow_stage: str | None = Query(default=None,
                                                      max_length=32),
                   assignee_email: str | None = Query(default=None,
                                                      max_length=254),
                   page: int | None = Query(default=None, ge=1),
                   page_size: int | None = Query(default=None, ge=1,
                                                 le=200),
                   authorization: str = Header(default=""), request: Request = None):
    """Paginated incident list, newest first (bootstrap remains the
    consolidated read). Filters: q, service, severity, status,
    workflow_stage, assignee_email."""
    if page_size is not None:
        limit = page_size
    if page is not None:
        offset = (page - 1) * limit
    result = store.list_incidents_page(
        _token(authorization, request), limit, offset, status,
        q=q, service=service, severity=severity,
        workflow_stage=workflow_stage, assignee_email=assignee_email)
    result["page"] = offset // limit + 1
    result["page_size"] = limit
    return result


@app.get("/api/memories")
def memories_page(limit: int = Query(default=50, ge=1, le=200),
                  offset: int = Query(default=0, ge=0, le=100000),
                  authorization: str = Header(default=""), request: Request = None):
    """Paginated memories, oldest first."""
    return store.list_memories_page(_token(authorization, request), limit, offset)


@app.post("/api/seed-demo")
def seed_demo(authorization: str = Header(default=""), request: Request = None):
    """Idempotent bulk seed into local SQLite: simulated stories."""
    if _PRODUCTION and os.getenv("ATHRIX_ALLOW_SEED",
                                 "0").strip() != "1":
        raise HTTPException(
            403, "Demo seeding is disabled in production "
                 "(ATHRIX_ALLOW_SEED=1 to allow).")
    return store.bulk_seed(_token(authorization, request), SEED_MEMORIES)



# ---- advanced operations (schema v5) ----
# Human-in-the-loop throughout: ATHRIX recommends, warns and remembers;
# an engineer decides, applies and verifies every fix. Mock memory is
# labelled NOT Hindsight wherever a retain result is reported.


class AssignBody(Body):
    assignee_email: str = Field(min_length=3, max_length=254)


class WorkflowBody(Body):
    stage: Literal["acknowledged", "investigating", "mitigated",
                   "escalated"]


@app.post("/api/incidents/{incident_id}/assign")
def assign_incident(incident_id: str, body: AssignBody,
                    authorization: str = Header(default=""),
                    request: Request = None):
    return store.assign_incident(_token(authorization, request),
                                 incident_id, body.assignee_email)


@app.post("/api/incidents/{incident_id}/workflow")
def workflow_incident(incident_id: str, body: WorkflowBody,
                      authorization: str = Header(default=""),
                      request: Request = None):
    return store.set_workflow(_token(authorization, request),
                              incident_id, body.stage)


def _retain_learning(token, memory, org_id):
    """Retain via the memory provider; on failure queue in the outbox.
    Returns (retained, queued, retain_payload). Never raises for a
    provider failure and never claims mock is Hindsight."""
    provider = get_provider([memory], org_id)
    try:
        try:
            _provider_guard(provider)
            retain = provider.retain(memory)
            _record_provider(provider, True)
        except MemoryUnavailable as e:
            _record_provider(provider, False)
            queued = store.enqueue_outbox(token, "retain",
                                          {"memory": memory},
                                          memory_key=memory.get("id"))
            return False, True, {
                "queued": True, "outbox_id": queued["id"],
                "provider": getattr(provider, "name", None),
                "is_hindsight": bool(getattr(provider, "is_hindsight",
                                             False)),
                "error": str(e),
                "note": "Saved locally; memory retain queued in the "
                        "outbox for retry. Not yet retained."}
        _log_activity(org_id, "retain", provider, result_count=1)
        return True, False, retain
    finally:
        _close_provider(provider)


def _postmortem_markdown(data, fields=None):
    inc = data["incident"]
    fields = fields or {}
    pm = data.get("postmortem") or {}
    def val(key):
        return fields.get(key) or pm.get(key) or ""
    lines = [
        f"# Postmortem: {inc['title']}",
        "",
        f"- Incident: #{inc['id']} ({inc['service']})",
        f"- Severity: {inc.get('severity')}  Priority: "
        f"{inc.get('priority')}  Status: {inc.get('status')}  "
        f"Workflow: {inc.get('workflow_stage')}",
        f"- Created: {inc.get('created_at_text')}  SLA due: "
        f"{inc.get('sla_due_at')}",
        f"- Assignee: {inc.get('assignee_name') or 'unassigned'}",
        "",
        "## Summary",
        val("summary") or inc.get("description") or inc.get("symptoms")
        or "(not recorded)",
        "",
        "## Root cause",
        val("root_cause") or "(not confirmed yet)",
        "",
        "## What worked",
        val("what_worked") or "(not recorded)",
        "",
        "## What failed",
        val("what_failed") or "(not recorded)",
        "",
        "## Resolution steps (recorded actions)",
    ]
    if data["actions"]:
        for a in data["actions"]:
            lines.append(f"- [{a.get('state')}] {a.get('action_text')}"
                         + (f" — evidence: {a['evidence']}"
                            if a.get("evidence") else ""))
    else:
        lines.append("- (none recorded)")
    lines += ["", "## Remembered outcomes for this incident"]
    if data["memories"]:
        for m in data["memories"]:
            lines.append(
                f"- {m.get('id')}: {m.get('fix_attempted')} -> "
                f"{m.get('outcome_state') or m.get('outcome')} "
                f"(root cause: {m.get('root_cause') or 'unrecorded'})")
    else:
        lines.append("- (no confirmed outcome retained yet)")
    lines += ["", "## Investigation notes"]
    if data["notes"]:
        for n in data["notes"]:
            lines.append(f"- {n.get('created_by_name')}: {n.get('note')}")
    else:
        lines.append("- (none)")
    items = fields.get("action_items") or pm.get("action_items") or []
    lines += ["", "## Action items"]
    lines += [f"- [ ] {item}" for item in items] or ["- (none)"]
    return redact("\n".join(lines) + "\n")


@app.get("/api/incidents/{incident_id}/postmortem")
def get_postmortem(incident_id: str,
                   authorization: str = Header(default=""),
                   request: Request = None):
    data = store.postmortem_data(_token(authorization, request),
                                 incident_id)
    pm = data.get("postmortem")
    retained = bool(pm and pm.get("learning_status") == "retained")
    return {"incident_id": data["incident"]["id"],
            "markdown": (pm or {}).get("markdown")
            or _postmortem_markdown(data),
            "generated_at": now_iso(),
            "postmortem": pm,
            "learning": {"retained": retained,
                         "memory_key": (pm or {}).get("memory_key"),
                         "status": (pm or {}).get(
                             "learning_status", "not_saved"),
                         "is_hindsight": _memory_mode() == "hindsight",
                         "note": ("Mock memory — NOT Hindsight."
                                  if _memory_mode() != "hindsight"
                                  else "Hindsight mode.")}}


class PostmortemBody(Body):
    summary: str = Field(default="", max_length=5000)
    root_cause: str = Field(default="", max_length=5000)
    what_worked: str = Field(default="", max_length=5000)
    what_failed: str = Field(default="", max_length=5000)
    action_items: list[str] = Field(default=[], max_length=50)


@app.post("/api/incidents/{incident_id}/postmortem")
def save_postmortem(incident_id: str, body: PostmortemBody,
                    authorization: str = Header(default=""),
                    request: Request = None):
    """Save the postmortem. Learning is retained to memory only when a
    confirmed outcome exists for the incident; otherwise it is stored
    locally with an honest status. Provider failure queues to outbox."""
    token = _token(authorization, request)
    data = store.postmortem_data(token, incident_id)
    inc = data["incident"]
    fields = {"summary": redact(body.summary),
              "root_cause": redact(body.root_cause),
              "what_worked": redact(body.what_worked),
              "what_failed": redact(body.what_failed),
              "action_items": redact_all(body.action_items)}
    if any(len(x) > 500 for x in fields["action_items"]):
        raise HTTPException(422, "Each action item must be at most 500 "
                                 "characters.")
    markdown = _postmortem_markdown(data, fields)
    confirmed = [m for m in data["memories"]
                 if m.get("outcome_state") in CONFIRMED_STATES
                 and m.get("source") != "postmortem"]
    memory_key = f"PM-{inc['id']}-{uuid.uuid4().hex[:8].upper()}"
    if not confirmed:
        saved = store.save_postmortem(
            token, incident_id, fields, markdown,
            "local_only_unconfirmed", None)
        return {**saved, "incident_id": inc["id"], "markdown": markdown,
                "generated_at": now_iso(), "queued": False,
                "retained": False,
                "learning": {"retained": False, "memory_key": None,
                             "status": "local_only_unconfirmed",
                             "note": "No engineer-confirmed outcome for "
                                     "this incident yet, so the "
                                     "postmortem is stored locally and "
                                     "not retained as memory learning."}}
    latest = confirmed[-1]
    now = now_iso()
    memory_fields = {
        "arc": inc.get("arc") or f"custom-{inc['id']}",
        "service": inc["service"], "title": inc["title"],
        "symptoms": inc.get("symptoms", ""),
        "recent_change": inc.get("recent_change", ""),
        "fix_attempted": fields["what_worked"]
        or latest.get("fix_attempted", ""),
        "outcome": latest.get("outcome") or "inconclusive",
        "outcome_state": latest.get("outcome_state"),
        "environment": inc.get("environment", "unspecified"),
        "evidence": latest.get("evidence", ""),
        "confirmed_by_name": latest.get("confirmed_by_name"),
        "confirmed_by_email": latest.get("confirmed_by_email"),
        "confirmed_at": now, "source_incident_id": inc["id"],
        "recurrence": latest.get("recurrence", ""),
        "root_cause": fields["root_cause"]
        or latest.get("root_cause", ""),
        "recommended_fix": fields["what_worked"],
        "first_check": "Read the postmortem learning for this service",
        "severity": inc.get("severity", "unspecified"),
        "occurred_at": now,
        "simulated": bool(latest.get("simulated")),
        "source": "postmortem"}
    memory = {"id": memory_key, **memory_fields}
    retained, queued, retain = _retain_learning(
        token, memory, data["organisation_id"])
    status = "retained" if retained else "queued"
    saved = store.save_postmortem(token, incident_id, fields, markdown,
                                  status, memory_key,
                                  memory_fields=memory_fields)
    return {**saved, "incident_id": inc["id"], "markdown": markdown,
            "generated_at": now, "queued": queued, "retain": retain,
            "retained": retained,
            "learning": {"retained": retained, "memory_key": memory_key,
                         "status": status,
                         "is_hindsight": retain.get("is_hindsight"),
                         "provider": retain.get("provider"),
                         "note": retain.get("note")}}


# ---- runbooks ----

def _runbook_guardrail(runbook):
    dangers = []
    for step in runbook.get("steps") or []:
        dangers += check_dangerous(step)
    dangers += check_dangerous(runbook.get("guardrails") or "")
    dangers = sorted(set(dangers))
    return {**runbook, "dangerous": bool(dangers),
            "guardrail_warning": bool(dangers), "dangers": dangers,
            "auto_execute": False,
            "guardrail_note": ("Contains steps flagged dangerous: "
                               + ", ".join(dangers)
                               + ". Human approval required; never a "
                                 "first step." if dangers else None)}


class RunbookBody(Body):
    title: str = Field(min_length=1, max_length=200)
    service: str = Field(default="", max_length=100)
    steps: list[str] = Field(default=[], max_length=50)
    guardrails: str = Field(default="", max_length=2000)


@app.get("/api/runbooks")
def list_runbooks(authorization: str = Header(default=""),
                  request: Request = None):
    result = store.list_runbooks(_token(authorization, request))
    items = [_runbook_guardrail(r) for r in result["items"]]
    return {"items": items, "runbooks": items}


@app.post("/api/runbooks")
def create_runbook(body: RunbookBody,
                   authorization: str = Header(default=""),
                   request: Request = None):
    if any(len(s) > 1000 for s in body.steps):
        raise HTTPException(422, "Each step must be at most 1000 "
                                 "characters.")
    result = store.create_runbook(
        _token(authorization, request), redact(body.title),
        redact(body.service), redact_all(body.steps),
        redact(body.guardrails))
    rb = _runbook_guardrail(result["runbook"])
    return {"runbook": rb, **rb}


@app.get("/api/runbooks/effectiveness")
def runbook_effectiveness(authorization: str = Header(default=""),
                          request: Request = None):
    return store.runbook_effectiveness(_token(authorization, request))


@app.get("/api/runbooks/{runbook_id}")
def get_runbook(runbook_id: str,
                authorization: str = Header(default=""),
                request: Request = None):
    rb = _runbook_guardrail(store.get_runbook(
        _token(authorization, request), runbook_id))
    return {"runbook": rb, **rb}


class RunbookRunBody(Body):
    incident_id: int | str | None = None
    outcome_state: Literal["verified_successful", "failed", "temporary",
                           "inconclusive"]
    minutes: float | None = Field(default=None, ge=0, le=100000)
    notes: str = Field(default="", max_length=5000)
    engineer_confirmed: bool = False


@app.post("/api/runbooks/{runbook_id}/runs")
def record_runbook_run(runbook_id: str, body: RunbookRunBody,
                       authorization: str = Header(default=""),
                       request: Request = None):
    if not body.engineer_confirmed:
        raise HTTPException(
            422, "engineer_confirmed=true is required: only an engineer "
                 "can confirm a runbook outcome (worked, failed, "
                 "temporary or inconclusive).")
    token = _token(authorization, request)
    result = store.record_runbook_run(
        token, runbook_id, body.incident_id, body.outcome_state,
        body.minutes, redact(body.notes))
    retained, queued, retain = _retain_learning(
        token, result["memory"], result["organisation_id"])
    return {**result, "runbook": _runbook_guardrail(result["runbook"]),
            "retained": retained, "queued": queued, "retain": retain,
            "learning": {"retained": retained,
                         "memory_key": result["memory"].get("id"),
                         "status": "retained" if retained else "queued"}}


@app.get("/api/intelligence/overview")
def intelligence_overview(authorization: str = Header(default=""),
                          request: Request = None):
    result = store.intelligence_overview(_token(authorization, request))
    result["runbook_recommendations"] = [
        {**r, "auto_execute": False}
        for r in result["runbook_recommendations"]]
    return result


# ---- dependencies ----

class DependencyBody(Body):
    service: str = Field(min_length=1, max_length=100)
    depends_on: str = Field(min_length=1, max_length=100)
    criticality: Literal["critical", "high", "medium", "low"] = "medium"
    note: str = Field(default="", max_length=1000)


@app.get("/api/dependencies")
def list_dependencies(authorization: str = Header(default=""),
                      request: Request = None):
    return store.list_dependencies(_token(authorization, request))


@app.post("/api/dependencies")
def create_dependency(body: DependencyBody,
                      authorization: str = Header(default=""),
                      request: Request = None):
    return store.create_dependency(
        _token(authorization, request), redact(body.service),
        redact(body.depends_on), body.criticality, redact(body.note))


@app.delete("/api/dependencies/{dependency_id}")
def delete_dependency(dependency_id: str,
                      authorization: str = Header(default=""),
                      request: Request = None):
    return store.delete_dependency(_token(authorization, request),
                                   dependency_id)


# ---- API keys + ingest ----

class ApiKeyBody(Body):
    name: str = Field(min_length=1, max_length=120)
    scopes: list[str] | None = Field(default=None, max_length=10)
    expires_days: int | None = Field(default=90, ge=1, le=3650)


@app.get("/api/api-keys")
def list_api_keys(authorization: str = Header(default=""),
                  request: Request = None):
    return store.list_api_keys(_token(authorization, request))


@app.post("/api/api-keys")
def create_api_key(body: ApiKeyBody,
                   authorization: str = Header(default=""),
                   request: Request = None):
    return store.create_api_key(_token(authorization, request),
                                redact(body.name), body.scopes,
                                body.expires_days)


@app.delete("/api/api-keys/{key_id}")
def revoke_api_key(key_id: str,
                   authorization: str = Header(default=""),
                   request: Request = None):
    return store.revoke_api_key(_token(authorization, request), key_id)


@app.post("/api/api-keys/{key_id}/rotate")
def rotate_api_key(key_id: str,
                   authorization: str = Header(default=""),
                   request: Request = None):
    return store.rotate_api_key(_token(authorization, request), key_id)


class IngestBody(Body):
    service: str = Field(min_length=1, max_length=100)
    title: str = Field(min_length=1, max_length=200)
    severity: Literal["critical", "high", "medium", "low",
                      "unspecified"] = "unspecified"
    description: str = Field(default="", max_length=5000)
    source: str = Field(default="webhook", max_length=100)
    fingerprint: str | None = Field(default=None, max_length=200)


@app.post("/api/ingest/alerts")
def ingest_alert(body: IngestBody, request: Request,
                 x_api_key: str = Header(default="", alias="X-API-Key")):
    """Webhook ingest: API-key auth only (no session/CSRF), scoped,
    rate-limited, deduplicated by fingerprint, secrets redacted."""
    _check_rate(request, "ingest",
                _limit_env("ATHRIX_RATE_INGEST_PER_MIN", 300))
    key = store.authenticate_api_key(x_api_key,
                                     required_scope="ingest:write")
    if not _rate_limit(f"ingest-key:{key['id']}",
                       _limit_env("ATHRIX_RATE_INGEST_KEY_PER_MIN", 120),
                       60):
        raise HTTPException(429, "Ingest rate limit for this API key. "
                                 "Wait a little and try again.")
    raw = {"service": body.service, "title": body.title,
           "description": body.description, "source": body.source}
    clean = {k: redact(v) for k, v in raw.items()}
    secret_detected = clean != raw
    shield_flags = scan_fields({"title": body.title,
                                "description": body.description})
    result = store.ingest_alert(
        key, clean["service"], clean["title"], body.severity,
        clean["description"], clean["source"] or "webhook",
        body.fingerprint, secret_detected=secret_detected)
    if shield_flags and not result.get("duplicate"):
        try:
            store.record_org_event(
                key["organisation_id"], "shield_prompt_injection",
                "ingest: " + ", ".join(
                    f"{f['pattern']} in {f['field']}"
                    for f in shield_flags))
        except Exception as e:
            _request_logger.warning("shield ingest audit failed: %s",
                                    type(e).__name__)
    return JSONResponse(status_code=200 if result["duplicate"] else 201,
                        content={**result,
                                 "shield_flags": shield_flags})


# ---- log preview ----

class LogPreviewBody(Body):
    text: str = Field(default="", max_length=50000)


_LEVEL_RE = re.compile(
    r"\b(CRITICAL|FATAL|ERROR|ERR|WARNING|WARN|INFO|DEBUG|TRACE)\b",
    re.IGNORECASE)


@app.post("/api/tools/log-preview")
def log_preview(body: LogPreviewBody,
                authorization: str = Header(default=""),
                request: Request = None):
    store.me(_token(authorization, request))  # auth required
    raw_lines = body.text.splitlines()
    lines, levels = [], Counter()
    for raw in raw_lines[:500]:
        match = _LEVEL_RE.search(raw)
        level = (match.group(1).upper() if match else "UNKNOWN")
        level = {"ERR": "ERROR", "WARNING": "WARN",
                 "FATAL": "CRITICAL"}.get(level, level)
        levels[level] += 1
        message = redact(raw)
        line_flags = scan_fields({"logs": [raw]})
        lines.append({"level": level, "message": message,
                      "redacted": message != raw,
                      "shield_flag": bool(line_flags),
                      "shield_flags": line_flags})
    redacted_text = "\n".join(x["message"] for x in lines)
    secrets_found = len(re.findall(r"\[REDACTED", redacted_text))
    shield_flags = scan_fields({"logs": raw_lines[:500]})
    return {"lines": lines, "levels": dict(levels),
            "secrets_found": secrets_found,
            "redacted_text": redacted_text,
            "shield_flags": shield_flags,
            "sanitized_text": strip_prompt_injection(redacted_text),
            "truncated": len(raw_lines) > 500,
            "note": "Preview only: nothing was stored. Redaction is "
                    "pattern-based; never paste real secrets. "
                    "Instruction-like lines are SHIELD-flagged and "
                    "removed in sanitized_text; log text is data, "
                    "never instructions."}


# ---- notifications / saved views ----

@app.get("/api/notifications")
def list_notifications(limit: int = Query(default=50, ge=1, le=200),
                       authorization: str = Header(default=""),
                       request: Request = None):
    return store.list_notifications(_token(authorization, request), limit)


class NotificationsReadBody(Body):
    ids: list[int] | None = Field(default=None, max_length=500)
    all: bool = False


@app.post("/api/notifications/read")
def read_notifications(body: NotificationsReadBody,
                       authorization: str = Header(default=""),
                       request: Request = None):
    # Empty body means mark all read (frontend convenience); explicit
    # ids limit the update to those notifications.
    return store.mark_notifications_read(
        _token(authorization, request), ids=body.ids,
        all_read=body.all or not body.ids)


class SavedViewBody(Body):
    name: str = Field(min_length=1, max_length=120)
    filters: dict[str, Any] = Field(default={})


@app.get("/api/saved-views")
def list_saved_views(authorization: str = Header(default=""),
                     request: Request = None):
    return store.list_saved_views(_token(authorization, request))


@app.post("/api/saved-views")
def create_saved_view(body: SavedViewBody,
                      authorization: str = Header(default=""),
                      request: Request = None):
    if len(json.dumps(body.filters)) > 4000:
        raise HTTPException(422, "filters are too large.")
    return store.create_saved_view(_token(authorization, request),
                                   redact(body.name), body.filters)


@app.delete("/api/saved-views/{view_id}")
def delete_saved_view(view_id: str,
                      authorization: str = Header(default=""),
                      request: Request = None):
    return store.delete_saved_view(_token(authorization, request),
                                  view_id)


# ---- exports / audit ----

_EXPORT_CAP = 5000  # SEC-16: bounded bulk export


def _csv_safe(value):
    """SEC-06 OWASP CSV formula-injection guard."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@",
                                                 "\t", "\r"):
        return "'" + value
    return value


def _export_payload(rows, fmt, filename, fields):
    truncated = len(rows) > _EXPORT_CAP
    rows = rows[:_EXPORT_CAP]
    if fmt == "json":
        return {"format": "json", "filename": filename + ".json",
                "items": rows, "truncated": truncated,
                "cap": _EXPORT_CAP}
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=fields,
                            extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({k: _csv_safe(
            json.dumps(row.get(k))
            if isinstance(row.get(k), (dict, list))
            else row.get(k)) for k in fields})
    return {"format": "csv", "filename": filename + ".csv",
            "content": buffer.getvalue(), "truncated": truncated,
            "cap": _EXPORT_CAP}


@app.get("/api/export/incidents")
def export_incidents(format: Literal["json", "csv"] = "json",
                     authorization: str = Header(default=""),
                     request: Request = None):
    rows = store.export_rows(_token(authorization, request), "incidents")
    return _export_payload(
        rows, format, "athrix-incidents",
        ["id", "service", "title", "severity", "priority", "status",
         "workflow_stage", "assignee_email", "source", "created_at_text",
         "sla_due_at", "description"])


@app.get("/api/export/audit")
def export_audit(format: Literal["json", "csv"] = "json",
                 authorization: str = Header(default=""),
                 request: Request = None):
    rows = store.export_rows(_token(authorization, request), "audit")
    return _export_payload(
        rows, format, "athrix-audit",
        ["id", "actor_name", "actor_email", "action", "detail",
         "event_at"])


@app.get("/api/audit")
def list_audit(limit: int = Query(default=100, ge=1, le=1000),
               authorization: str = Header(default=""),
               request: Request = None):
    return store.list_audit(_token(authorization, request), limit)


# ---- sessions ----

@app.get("/api/sessions")
def list_sessions(authorization: str = Header(default=""),
                  request: Request = None):
    return store.list_sessions(_token(authorization, request))


@app.delete("/api/sessions/{session_id}")
def revoke_session(session_id: str,
                   authorization: str = Header(default=""),
                   request: Request = None):
    return store.revoke_session(_token(authorization, request),
                                session_id)


# ---- org settings / retention ----

class OrgSettingsBody(Body):
    mfa_required: bool | None = None
    retention_days: int | None = Field(default=None, ge=1, le=3650)


@app.get("/api/org/settings")
def get_org_settings(authorization: str = Header(default=""),
                     request: Request = None):
    return store.org_settings(_token(authorization, request))


@app.post("/api/org/settings")
def update_org_settings(body: OrgSettingsBody,
                        authorization: str = Header(default=""),
                        request: Request = None):
    return store.update_org_settings(_token(authorization, request),
                                     mfa_required=body.mfa_required,
                                     retention_days=body.retention_days)


class RetentionBody(Body):
    dry_run: bool = True
    confirm: bool = False


@app.post("/api/org/retention/purge")
def retention_purge(body: RetentionBody,
                    authorization: str = Header(default=""),
                    request: Request = None):
    return store.retention_purge(_token(authorization, request),
                                 dry_run=body.dry_run,
                                 confirm=body.confirm)


# ---- outbox ----

@app.get("/api/outbox")
def list_outbox(authorization: str = Header(default=""),
                request: Request = None):
    return store.list_outbox(_token(authorization, request))


def _retry_outbox(token):
    """Bounded human-requested retry of pending retain jobs (max 50
    per call from pending_outbox; attempts increment, failed after
    5). Deliberately bypasses the circuit-breaker guard — this IS
    the recovery action — and records the outcome on the breaker."""
    jobs = store.pending_outbox(token)
    org_id = store.me(token)["organisation"]["id"]
    results = []
    for job in jobs:
        memory = (job.get("payload") or {}).get("memory") or {}
        provider = get_provider([memory], org_id)
        try:
            try:
                provider.retain(memory)
            except MemoryUnavailable as e:
                _record_provider(provider, False)
                results.append(store.update_outbox_result(
                    token, job["id"], False, error=str(e)))
            else:
                _record_provider(provider, True)
                _log_activity(org_id, "retain", provider, result_count=1)
                results.append(store.update_outbox_result(
                    token, job["id"], True))
        finally:
            _close_provider(provider)
    summary = store.list_outbox(token)
    return {"processed": len(results), "results": results,
            "pending": summary["pending"], "done": summary["done"],
            "failed": summary["failed"]}


@app.post("/api/outbox/retry")
def retry_outbox(authorization: str = Header(default=""),
                 request: Request = None):
    """Manually retry pending retain jobs (overrides backoff timing).
    Attempts increment; a job is failed after 5 attempts."""
    _check_rate(request, "outbox-retry",
                _limit_env("ATHRIX_RATE_MEMORY_PER_MIN", 60))
    return _retry_outbox(_token(authorization, request))


# ---- ATHRIX SHIELD / SELF-HEAL / FUTUREGUARD (P1/P2) ----
# Human-in-the-loop throughout: SHIELD alerts and contains by
# flagging/stripping/revocation advice (never auto-disables critical
# services or accounts), SELF-HEAL runs only allowlisted reversible
# human-requested recovery, FUTUREGUARD predicts from evidence and
# learns only from engineer-confirmed outcomes. Mock memory stays
# labelled NOT Hindsight in every payload below.


def _shield_status(token):
    data = store.shield_data(token)  # owner/admin; org-scoped
    alerts = derive_security_alerts(
        data["recent_security_events"],
        data["security_notifications"],
        failed_logins_recent=data["failed_logins_recent"])
    for alert in alerts:  # display aliases; classification is canonical
        alert.setdefault("created_at", alert.get("last_at"))
        alert.setdefault("detail", "; ".join(alert.get("evidence", [])))
    secrets = secret_checks()
    suspicious = [a for a in alerts
                  if a["classification"] == "suspicious"]
    confirmed = [a for a in alerts
                 if a["classification"] == "confirmed"]
    posture = ("confirmed_alert" if confirmed else
               "suspicious_activity" if suspicious else
               "attention" if not secrets["ok"] else "ok")
    checks = [
        {"name": f"Secret {s['name']}",
         "status": s["strength"],
         "detail": f"present={s['present']}; required when "
                   f"{s['required_when']}; backend-only, value "
                   "never shown"}
        for s in secrets["secrets"]]
    checks += [
        {"name": f"Provider URL {u['name']}",
         "status": ("safe" if u["safe"] else
                    "unsafe" if u["configured"] else "not configured"),
         "detail": u.get("error") or "SSRF/redirect validation "
                                      "applied where used"}
        for u in secrets["provider_urls"]]
    checks.append({
        "name": "MFA required (organisation policy)",
        "status": "required" if data["mfa_required"] else "optional",
        "detail": f"{data['users_mfa_enabled']}/{data['users']} "
                  "user(s) have MFA enabled"})
    return {
        "product": "ATHRIX SHIELD",
        "posture": posture, "status": posture,
        "secrets": secrets,
        "secrets_backend_only": True,
        "checks": checks,
        "mfa_required": data["mfa_required"],
        "mfa": {"required": data["mfa_required"],
                "enabled": data["users_mfa_enabled"],
                "coverage": (round(data["users_mfa_enabled"]
                                   / data["users"], 3)
                             if data["users"] else None)},
        "users": data["users"],
        "users_mfa_enabled": data["users_mfa_enabled"],
        "sessions": {"active": data["sessions_active"]},
        "sessions_count": data["sessions_active"],
        "active_sessions": data["sessions_active"],
        "api_keys": data["api_keys"],
        "api_keys_active": data["api_keys"]["active"],
        "active_api_keys": data["api_keys"]["active"],
        "api_keys_expiring": data["api_keys"]["expiring_within_14d"],
        "suspicious_count": len(suspicious),
        "confirmed_count": len(confirmed),
        "failed_logins_recent": data["failed_logins_recent"],
        "recent_security_events": data["recent_security_events"],
        "security_alerts": alerts,
        "alerts": {
            "suspicious": [a for a in alerts
                           if a["classification"] == "suspicious"],
            "confirmed": [a for a in alerts
                          if a["classification"] == "confirmed"]},
        "note": "Suspicious alerts need a human look; confirmed "
                "alerts exist only from engineer-confirmed records. "
                "ATHRIX never auto-disables accounts or critical "
                "services — contain by revoking sessions/API keys "
                "and preserving audit evidence."}


@app.get("/api/shield/status")
def shield_status(authorization: str = Header(default=""),
                  request: Request = None):
    return _shield_status(_token(authorization, request))


def _selfheal_status(token):
    data = store.selfheal_data(token)
    org_id = data["organisation_id"]
    mode, mode_error = validate_memory_config()
    try:
        store.ping()
        info = _schema_info_cached()
        database = {"ok": info.get("integrity") == "ok",
                    "schema_version": info.get("schema_version"),
                    "table_count": info.get("table_count"),
                    "integrity": info.get("integrity")}
    except StoreError as e:
        database = {"ok": False, "error": str(e)}
    try:
        disk_free_mb = shutil.disk_usage(
            str(store.path.parent)).free // (1024 * 1024)
    except OSError:
        disk_free_mb = None
    try:
        db_size_mb = round(store.path.stat().st_size / (1024 * 1024), 3)
    except OSError:
        db_size_mb = 0
    ml = _ml_summary(train=False)
    breaker = _MEMORY_BREAKER.snapshot()
    breaker["source"] = "memory_provider_calls"
    if breaker["failures"] == 0 and data["outbox"]["failed"]:
        # No provider failures this process (e.g. after restart):
        # derive an honest breaker view from persisted outbox
        # failures instead of claiming a clean history.
        breaker = {**breaker,
                   "state": ("open" if data["outbox"]["failed"] >= 3
                             else "closed"),
                   "failures": data["outbox"]["failed"],
                   "source": "derived_from_outbox_failures"}
    checks = {
        "backend": {"ok": True, "status": "up",
                    "note": "This response itself is the check."},
        "database": database,
        "hindsight_config": {
            "ok": not mode_error, "mode": mode,
            "is_hindsight": mode == "hindsight" and not mode_error,
            "error": mode_error,
            "note": ("Local mock TF-IDF — NOT Hindsight; intake and "
                     "outbox still work, memory is unavailable as "
                     "Hindsight." if mode != "hindsight" else
                     "Hindsight configured; not probed by this "
                     "check.")},
        "memory_mode": mode,
        "outbox_pending": data["outbox"]["pending"],
        "outbox_failed": data["outbox"]["failed"],
        "outbox": data["outbox"],
        "ml": {"ok": not ml.get("error"),
               "available": ml.get("available"),
               "version": ml.get("version")},
        "disk_free_mb": disk_free_mb,
        "db_size_mb": db_size_mb,
        "uptime_s": round(time.time() - _PROCESS_STARTED, 1),
        "failed_ops_recent": data["failed_ops_recent"],
    }
    reasons = []
    if not database["ok"]:
        state = "Unavailable"
        reasons.append("database check failed")
    else:
        if mode_error:
            reasons.append("memory configuration error")
        if data["outbox"]["pending"]:
            reasons.append(f"{data['outbox']['pending']} retain(s) "
                           "queued in the outbox")
        if data["outbox"]["failed"]:
            reasons.append(f"{data['outbox']['failed']} outbox "
                           "retain(s) failed after bounded retries")
        if breaker["state"] == "open":
            reasons.append("memory provider circuit breaker open")
        if disk_free_mb is not None and disk_free_mb < 100:
            reasons.append("disk free space below 100 MB")
        if ml.get("error"):
            reasons.append("pattern ML unavailable")
        with _RECOVERY_LOCK:
            recovering = org_id in _RECOVERY_IN_PROGRESS or (
                time.time() - _LAST_RECOVERY.get(org_id, 0) < 120
                and data["outbox"]["pending"] > 0)
        if recovering:
            state = "Recovering"
            reasons.append("human-requested recovery in progress / "
                           "recently run with work still queued")
        elif reasons:
            state = "Degraded"
        else:
            state = "Healthy"
    recovery_log = [{**e, "at": e.get("event_at"),
                     "result": "recorded"}
                    for e in data["recovery_log"]]
    checks_list = [
        {"name": name,
         "status": ("ok" if isinstance(value, dict)
                    and value.get("ok") else
                    "attention" if isinstance(value, dict)
                    else "measured"),
         "detail": (value.get("note") or value.get("error") or ""
                    if isinstance(value, dict) else str(value))}
        for name, value in checks.items()]
    return {
        "product": "ATHRIX SELF-HEAL", "state": state,
        "status": state, "checked_at": now_iso(),
        "reasons": reasons, "checks": checks,
        "checks_list": checks_list,
        "outbox": data["outbox"],
        "memory_status": checks["hindsight_config"]["note"],
        "circuit_breaker": breaker,
        "recovery_log": recovery_log,
        "graceful_degradation": (
            "Incident intake is preserved in SQLite when memory is "
            "unavailable; retains queue in the outbox with bounded "
            "exponential backoff and are labelled queued, never "
            "claimed retained."),
        "note": "Measured state only — no uptime percentage is "
                "claimed. Recovery actions are allowlisted, "
                "reversible, bounded and human-requested."}


@app.get("/api/selfheal/status")
def selfheal_status(authorization: str = Header(default=""),
                    request: Request = None):
    return _selfheal_status(_token(authorization, request))


class RecoverBody(Body):
    action: str = Field(min_length=1, max_length=100)
    # Accepted for UI compatibility; the authenticated human request
    # itself is the approval, these flags change nothing.
    human_approved: bool = False
    human_confirmed: bool = False


@app.post("/api/selfheal/recover")
def selfheal_recover(body: RecoverBody,
                     authorization: str = Header(default=""),
                     request: Request = None):
    """Allowlisted reversible recovery only, human-authenticated,
    audited, bounded. Destructive/auth/deploy/restart actions are
    rejected — a human operator does those outside SELF-HEAL."""
    _check_rate(request, "selfheal-recover",
                _limit_env("ATHRIX_RATE_MEMORY_PER_MIN", 60))
    token = _token(authorization, request)
    # "allowlisted_recovery" (UI wording) = retry_outbox + recheck,
    # still only the allowlisted reversible actions.
    action = ("retry_outbox" if body.action == "allowlisted_recovery"
              else body.action)
    error = validate_recovery_action(action)
    if error:
        raise HTTPException(400, error)
    org_id = store.me(token)["organisation"]["id"]
    with _RECOVERY_LOCK:
        _RECOVERY_IN_PROGRESS.add(org_id)
    try:
        if action == "retry_outbox":
            result = _retry_outbox(token)
            detail = (f"retry_outbox: processed={result['processed']} "
                      f"pending={result['pending']} "
                      f"failed={result['failed']}")
        else:  # recheck_health
            before = _selfheal_status(token)
            result = {"state": before["state"],
                      "reasons": before["reasons"],
                      "checks": before["checks"]}
            detail = f"recheck_health: state={before['state']}"
    finally:
        with _RECOVERY_LOCK:
            _RECOVERY_IN_PROGRESS.discard(org_id)
            _LAST_RECOVERY[org_id] = time.time()
    store.audit_and_notify(token, "selfheal_recover", detail,
                           kind="selfheal_recovery",
                           title=f"SELF-HEAL recovery: {detail}")
    return {"action": action, "requested_action": body.action,
            "result": result, "detail": detail,
            "reversible": True, "bounded": True,
            "human_requested": True, "auto_execute": False,
            "selfheal": _selfheal_status(token)}


def _futureguard_payload(token):
    data = _bootstrap(token)
    intel = store.intelligence_overview(token)
    runbooks = store.runbook_effectiveness(token)["items"]
    deps = store.list_dependencies(token)["items"]
    predictions = build_futureguard(
        data["incidents"], data["memories"],
        intel.get("recurrence_risk"), intel.get("blast_radius"),
        intel.get("what_changed"), runbooks, deps)
    events = store.futureguard_events(token)
    latest = {}
    for e in events:  # newest first
        service = str(e.get("detail") or "").split(":")[0].strip()
        latest.setdefault(service, []).append(e)
    for p in predictions:
        evs = latest.get(p["service"], [])
        p["acknowledged"] = any(
            e["action"] == "futureguard_ack" for e in evs)
        p["acknowledged_at"] = next(
            (e["event_at"] for e in evs
             if e["action"] == "futureguard_ack"), None)
        p["status"] = ("acknowledged" if p["acknowledged"]
                       else "predicted")
        outcome = next((e for e in evs if e["action"].startswith(
            "futureguard_outcome_")), None)
        p["last_confirmed_outcome"] = (
            outcome["action"].replace("futureguard_outcome_", "")
            if outcome else None)
        p["last_event_at"] = evs[0]["event_at"] if evs else None
    return {
        "product": "ATHRIX FUTUREGUARD",
        "headline": "WHAT COULD BREAK NEXT?",
        "predictions": predictions,
        "generated_at": now_iso(),
        "data_basis": {
            "incidents": len(data["incidents"]),
            "memories": len(data["memories"]),
            "simulated_memories": sum(
                1 for m in data["memories"] if m.get("simulated")),
            "dependencies": len(deps),
            "runbooks": len(runbooks),
            "source": "this organisation's stored recurrence, "
                      "blast radius, what-changed and runbook "
                      "failure data only"},
        "note": "Predicted, not confirmed: risk scores are "
                "transparent evidence tallies, not probabilities. "
                "A prediction becomes learning only when an "
                "engineer records a confirmed outcome."}


@app.get("/api/futureguard")
def futureguard(authorization: str = Header(default=""),
                request: Request = None):
    return _futureguard_payload(_token(authorization, request))


class FutureGuardAckBody(Body):
    # Canonical: {service, note}. id/prediction_id (== service) and
    # the UI confirmation flags are accepted aliases.
    service: str = Field(default="", max_length=100)
    id: str = Field(default="", max_length=100)
    prediction_id: str = Field(default="", max_length=100)
    risk_id: str = Field(default="", max_length=100)
    note: str = Field(default="", max_length=2000)
    acknowledged: bool = False
    human_confirmed: bool = False


@app.post("/api/futureguard/ack")
def futureguard_ack(body: FutureGuardAckBody,
                    authorization: str = Header(default=""),
                    request: Request = None):
    token = _token(authorization, request)
    service = redact(body.service or body.prediction_id
                     or body.id or body.risk_id)
    if not service:
        raise HTTPException(422, "service (or prediction_id) is "
                                 "required.")
    detail = f"{service}: {redact(body.note) or 'acknowledged'}"
    try:
        platform_store.upsert_prediction(token, service, "Medium", [], "")
        platform_store.set_prediction_status(
            token, service, "acknowledged", redact(body.note))
    except Exception:
        pass  # audit trail below remains the record
    store.audit_and_notify(
        token, "futureguard_ack", detail, kind="futureguard_ack",
        title=f"FUTUREGUARD prediction acknowledged for {service}")
    return {"service": service, "acknowledged": True,
            "note": redact(body.note),
            "predicted_vs_confirmed": "predicted",
            "recorded_at": now_iso()}


class FutureGuardOutcomeBody(Body):
    # Canonical outcome: occurred | prevented | false_alarm.
    # UI aliases confirmed/happened -> occurred,
    # did_not_occur -> false_alarm.
    service: str = Field(default="", max_length=100)
    id: str = Field(default="", max_length=100)
    prediction_id: str = Field(default="", max_length=100)
    risk_id: str = Field(default="", max_length=100)
    outcome: Literal["occurred", "prevented", "false_alarm",
                     "confirmed", "happened", "did_not_occur"]
    note: str = Field(default="", max_length=2000)
    engineer_confirmed: bool = False
    human_confirmed: bool = False
    confirmed: bool = False


@app.post("/api/futureguard/outcome")
def futureguard_outcome(body: FutureGuardOutcomeBody,
                        authorization: str = Header(default=""),
                        request: Request = None):
    """Engineer-confirmed outcome only. Records audit+notification
    and retains the lesson as a memory via provider/outbox, so
    FUTUREGUARD learns from verified results — never from its own
    predictions."""
    if not body.engineer_confirmed:
        raise HTTPException(
            422, "engineer_confirmed=true is required: only an "
                 "engineer can confirm whether a prediction "
                 "occurred, was prevented, or was a false alarm.")
    token = _token(authorization, request)
    service = redact(body.service or body.prediction_id
                     or body.id or body.risk_id)
    if not service:
        raise HTTPException(422, "service (or prediction_id) is "
                                 "required.")
    outcome = {"confirmed": "occurred", "happened": "occurred",
               "did_not_occur": "false_alarm"}.get(body.outcome,
                                                   body.outcome)
    note = redact(body.note)
    payload = _futureguard_payload(token)
    prediction = next((p for p in payload["predictions"]
                       if p["service"] == service), None)
    now = now_iso()
    memory_key = f"FG-{uuid.uuid4().hex[:12].upper()}"
    slug = re.sub(r"[^a-z0-9]+", "-", service.lower()).strip("-")
    fields = {
        "arc": f"futureguard-{slug or 'service'}",
        "service": service,
        "title": f"FUTUREGUARD outcome ({outcome}): {service}",
        "symptoms": "; ".join((prediction or {}).get("signals", [])),
        "recent_change": "",
        "fix_attempted": (prediction or {}).get(
            "preventive_action") or note or "See outcome note",
        "outcome": outcome, "outcome_state": "inconclusive",
        "environment": "unspecified",
        "evidence": note or "Engineer-confirmed FUTUREGUARD outcome",
        "confirmed_at": now, "source_incident_id": None,
        "recurrence": outcome, "root_cause": "",
        "recommended_fix": (prediction or {}).get(
            "preventive_action", ""),
        "first_check": ((prediction or {}).get("prep_checklist")
                        or [""])[0],
        "severity": "unspecified", "occurred_at": now,
        "simulated": False, "source": "futureguard"}
    saved = store.insert_learning_memory(token, memory_key, fields)
    retained, queued, retain = _retain_learning(
        token, saved["memory"], saved["organisation_id"])
    try:
        platform_store.upsert_prediction(
            token, service,
            (prediction or {}).get("risk_level", "Medium"),
            (prediction or {}).get("signals", []),
            (prediction or {}).get("preventive_action", ""))
        platform_store.set_prediction_status(
            token, service,
            "confirmed" if outcome in ("occurred", "prevented")
            else "disproved", note)
    except Exception:
        pass
    store.audit_and_notify(
        token, f"futureguard_outcome_{outcome}",
        f"{service}: {note or outcome}",
        kind="futureguard_outcome",
        title=f"FUTUREGUARD outcome for {service}: {outcome}")
    return {"service": service, "outcome": outcome,
            "predicted_vs_confirmed": "confirmed",
            "prediction": prediction,
            "memory_key": memory_key,
            "retained": retained, "queued": queued,
            "retain": retain,
            "learning": {"retained": retained, "queued": queued,
                         "memory_key": memory_key,
                         "status": "retained" if retained else "queued",
                         "is_hindsight": retain.get("is_hindsight"),
                         "note": retain.get("note")},
            "recorded_at": now}


@app.get("/api/dependencies/risk-map")
def dependencies_risk_map(authorization: str = Header(default=""),
                          request: Request = None):
    token = _token(authorization, request)
    data = _bootstrap(token)
    intel = store.intelligence_overview(token)
    deps = store.list_dependencies(token)["items"]
    result = dependency_risk_map(
        deps, data["incidents"], intel.get("recurrence_risk"),
        intel.get("blast_radius"))
    return {**result, "generated_at": now_iso(),
            "note": "Cascades are potential (predicted from the "
                    "dependency map), not confirmed failures."}


@app.get("/api/command-centre")
def command_centre(authorization: str = Header(default=""),
                   request: Request = None):
    """Incident Command Centre aggregate: actual incidents/SLA,
    health, SELF-HEAL, SHIELD, FUTUREGUARD top risks, Hindsight
    activity and security alerts — predicted vs confirmed kept
    distinct throughout."""
    token = _token(authorization, request)
    data = _bootstrap(token)
    org_id = (data.get("organisation") or {}).get("id")
    intel = store.intelligence_overview(token)
    incidents = data["incidents"]
    open_inc = [i for i in incidents if i.get("status") != "resolved"]
    try:
        shield = _shield_status(token)
        security_alerts = shield["security_alerts"]
    except StoreError as e:
        if e.status != 403:
            raise
        shield = {"restricted": True,
                  "note": "SHIELD detail requires the owner/admin "
                          "role; secret checks remain backend-only.",
                  "secrets_ok": secret_checks()["ok"],
                  "alerts": {"suspicious": [], "confirmed": []}}
        security_alerts = []
    futureguard = _futureguard_payload(token)
    status = _service_status()
    changed = intel.get("what_changed") or []
    return {
        "product": "ATHRIX Incident Command Centre",
        "generated_at": now_iso(),
        "incidents": {
            "total": len(incidents), "open": len(open_inc),
            "resolved": len(incidents) - len(open_inc),
            "open_by_severity": dict(Counter(
                i.get("severity") or "unspecified" for i in open_inc)),
            "open_by_workflow": dict(Counter(
                i.get("workflow_stage") or "new" for i in open_inc)),
            "recent": [{"id": i["id"], "service": i["service"],
                        "title": i["title"],
                        "severity": i.get("severity"),
                        "status": i.get("status"),
                        "workflow_stage": i.get("workflow_stage")}
                       for i in incidents[-10:]][::-1]},
        "sla": intel.get("sla"),
        "health": {"ok": status["ok"],
                   "memory_mode": status["memory_mode"],
                   "memory": status["memory"],
                   "database": {k: status["database"].get(k) for k in
                                ("schema_version", "table_count",
                                 "integrity")},
                   "ml_pattern_model": status["ml_pattern_model"],
                   "llm": status["llm"]},
        "selfheal": _selfheal_status(token),
        "shield": shield,
        "security": {
            "suspicious": sum(1 for a in security_alerts
                              if a["classification"] == "suspicious"),
            "confirmed": sum(1 for a in security_alerts
                             if a["classification"] == "confirmed")},
        "futureguard_top": futureguard["predictions"][:3],
        "futureguard": {
            "headline": futureguard["headline"],
            "predictions": len(futureguard["predictions"]),
            "top_risk_level": (futureguard["predictions"][0]
                               ["risk_level"]
                               if futureguard["predictions"] else None),
            "top": futureguard["predictions"][:3]},
        "futureguard_headline": futureguard["headline"],
        "action_items": [
            p["preventive_action"]
            for p in futureguard["predictions"][:3]]
        + [a["recommended_action"] for a in security_alerts[:2]],
        "hindsight_activity": _memory_activity(data, org_id),
        "security_alerts": security_alerts,
        "deploy_risk": {
            "level": (futureguard["predictions"][0]["risk_level"]
                      if futureguard["predictions"] else None),
            "basis": "FUTUREGUARD top predicted risk; see "
                     "deploy_risk_note"},
        "deploy_risk_note": (
            f"Most-linked recent change: {changed[0]['change']} "
            f"({changed[0]['incidents']} incident(s), services: "
            f"{', '.join(changed[0]['services'])}). Run a deploy-"
            "risk check before repeating it."
            if changed else
            "No recent-change/deploy linkage recorded yet; deploy "
            "risk is unmeasured, not zero. Record recent_change on "
            "incidents or run /api/deploys/risk-check."),
        "note": "Actual incidents, predicted FUTUREGUARD risks and "
                "simulated seed data are labelled distinctly; mock "
                "memory is NOT Hindsight."}



# ---- Master Mission platform modules ----
from . import platform as _platform  # noqa: E402
from .platform_store import PlatformStore  # noqa: E402

platform_store = PlatformStore(store)


def _platform_data(token):
    data = _bootstrap(token)
    deps = store.list_dependencies(token)["items"]
    return data, deps


@app.get("/api/sentinel")
def sentinel(authorization: str = Header(default=""),
             request: Request = None):
    token = _token(authorization, request)
    try:
        audit = store.list_audit(token, limit=500)["items"]
    except StoreError:
        audit = []  # non-admin: recorded events still visible
    try:
        sessions = store.list_sessions(token)["items"]
    except Exception:
        sessions = []
    try:
        alerts = _shield_status(token)["security_alerts"]
    except StoreError:
        alerts = []
    result = _platform.sentinel_overview(audit, sessions, alerts)
    result["recorded_events"] = platform_store.list_security_events(token)
    return result


class SentinelEventBody(Body):
    kind: str = Field(min_length=1, max_length=80)
    severity: Literal["Low", "Medium", "High", "Critical"] = "Medium"
    title: str = Field(min_length=1, max_length=200)
    detail: str = Field(default="", max_length=2000)


@app.post("/api/sentinel/events")
def sentinel_event(body: SentinelEventBody,
                   authorization: str = Header(default=""),
                   request: Request = None):
    token = _token(authorization, request)
    event = platform_store.record_security_event(
        token, redact(body.kind), body.severity, redact(body.title),
        redact(body.detail))
    # Phase 4: Sentinel intake connects to Incident + Recall.
    if body.severity in ("High", "Critical"):
        try:
            created = _create_and_diagnose(token, {
                "service": redact(body.kind)[:100] or "sentinel",
                "title": redact(body.title)[:200],
                "symptoms": redact(body.detail)[:2000]
                or redact(body.title),
                "description": "Created from Sentinel intake "
                               f"event {event.get('id')}",
                "severity": body.severity.lower(),
                "environment": "production",
                "source": "sentinel"})
            event = {**event,
                     "incident_id": created["incident"]["id"],
                     "diagnosis_available":
                         created.get("diagnosis") is not None}
        except Exception as e:
            event = {**event, "incident_error": type(e).__name__}
    return event


@app.post("/api/sentinel/events/{event_id}/ack")
def sentinel_ack(event_id: int,
                 authorization: str = Header(default=""),
                 request: Request = None):
    return platform_store.ack_security_event(
        _token(authorization, request), event_id)


@app.get("/api/digital-twin")
def digital_twin(authorization: str = Header(default=""),
                 request: Request = None):
    token = _token(authorization, request)
    data, deps = _platform_data(token)
    result = _platform.twin_model(deps, data["incidents"],
                                  data["memories"])
    result["scenarios"] = platform_store.list_twin_scenarios(token)
    return result


class TwinSimulateBody(Body):
    service: str = Field(min_length=1, max_length=100)
    failure_type: str = Field(min_length=1, max_length=60)


@app.post("/api/digital-twin/simulate")
def digital_twin_simulate(body: TwinSimulateBody,
                          authorization: str = Header(default=""),
                          request: Request = None):
    token = _token(authorization, request)
    data, deps = _platform_data(token)
    try:
        result = _platform.twin_simulate(
            deps, data["incidents"], data["memories"],
            redact(body.service), body.failure_type)
    except ValueError as e:
        raise HTTPException(422, str(e))
    saved = platform_store.save_twin_scenario(
        token, result["service"], body.failure_type, result)
    return {**result, "scenario_id": saved["id"]}


@app.get("/api/chaos-predictor")
def chaos_predictor(authorization: str = Header(default=""),
                    request: Request = None):
    token = _token(authorization, request)
    data, deps = _platform_data(token)
    return _platform.chaos_scenarios(deps, data["incidents"],
                                     data["memories"])


class DeploymentGuardBody(Body):
    service: str = Field(default="", max_length=100)
    diff: str = Field(min_length=1, max_length=60000)


@app.post("/api/deployment-guard/assess")
def deployment_guard_assess(body: DeploymentGuardBody,
                            authorization: str = Header(default=""),
                            request: Request = None):
    token = _token(authorization, request)
    data, deps = _platform_data(token)
    clean = strip_prompt_injection(redact(body.diff))
    result = _platform.deployment_guard(
        clean, redact(body.service), data["memories"], deps)
    saved = platform_store.save_deployment_assessment(
        token, result["service"] or "", result["risk_level"],
        result["warnings"], clean)
    # Phase 4: link assessment to FutureGuard risks + Drift Watch.
    fg = _futureguard_payload(token)["predictions"]
    linked = [x for x in fg
              if not result["service"]
              or x.get("service") == result["service"]]
    drift = []
    try:
        drift = enterprise_store.list_drift(token)
    except Exception:
        drift = []
    return {**result, "assessment_id": saved["id"],
            "futureguard_linked_risks": linked[:5],
            "drift_records": len(drift)}


@app.get("/api/deployment-guard")
def deployment_guard_list(authorization: str = Header(default=""),
                          request: Request = None):
    token = _token(authorization, request)
    return {"module": "ATHRIX DEPLOYMENT GUARD",
            "assessments": platform_store.list_deployment_assessments(token),
            "integration": "Manual diff/paste; Git/CI not connected "
                           "without authorised credentials."}


@app.get("/api/team-brain")
def team_brain(query: str = Query(default="", max_length=200),
               authorization: str = Header(default=""),
               request: Request = None):
    token = _token(authorization, request)
    data, _deps = _platform_data(token)
    runbooks = store.list_runbooks(token)["items"]
    notes = platform_store.list_notes(token)
    result = _platform.team_brain(data["incidents"], data["memories"],
                                  runbooks, notes, redact(query))
    result["tasks"] = platform_store.list_tasks(token)
    return result


class TeamNoteBody(Body):
    kind: Literal["decision", "handover", "lesson", "ownership"] = "decision"
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(default="", max_length=5000)
    service: str = Field(default="", max_length=100)


@app.post("/api/team-brain/notes")
def team_brain_note(body: TeamNoteBody,
                    authorization: str = Header(default=""),
                    request: Request = None):
    return platform_store.create_note(
        _token(authorization, request), body.kind, redact(body.title),
        redact(body.body), redact(body.service))


@app.get("/api/rootcause-dna")
def rootcause_dna(authorization: str = Header(default=""),
                  request: Request = None):
    token = _token(authorization, request)
    data, deps = _platform_data(token)
    return _platform.rootcause_dna(data["incidents"], data["memories"],
                                   deps)


@app.get("/api/cost-guard")
def cost_guard(authorization: str = Header(default=""),
               request: Request = None):
    token = _token(authorization, request)
    rows = platform_store.list_costs(token)
    if not rows:
        data, deps = _platform_data(token)
        services = _platform.all_services(deps, data["incidents"],
                                          data["memories"])[:6]
        rows = _platform.simulated_cost_observations(services)
    return _platform.cost_analysis(rows)


class CostBody(Body):
    service: str = Field(min_length=1, max_length=100)
    amount: float = Field(ge=0, le=100000000)
    currency: str = Field(default="USD", max_length=8)


@app.post("/api/cost-guard/observations")
def cost_record(body: CostBody,
                authorization: str = Header(default=""),
                request: Request = None):
    return platform_store.record_cost(
        _token(authorization, request), redact(body.service),
        body.amount, redact(body.currency))


@app.get("/api/commander")
def commander(authorization: str = Header(default=""),
              request: Request = None):
    token = _token(authorization, request)
    data, _deps = _platform_data(token)
    fg = _futureguard_payload(token)["predictions"]
    try:
        alerts = _shield_status(token)["security_alerts"]
    except StoreError:
        alerts = []
    return _platform.commander_overview(
        data["incidents"], platform_store.list_tasks(token), fg, alerts)


class TaskBody(Body):
    title: str = Field(min_length=1, max_length=200)
    incident_id: int = None
    assignee_email: str = Field(default="", max_length=200)


@app.post("/api/commander/tasks")
def commander_task_create(body: TaskBody,
                          authorization: str = Header(default=""),
                          request: Request = None):
    return platform_store.create_task(
        _token(authorization, request), redact(body.title),
        body.incident_id, redact(body.assignee_email) or None)


class TaskUpdateBody(Body):
    status: Literal["open", "acknowledged", "in_progress", "done",
                    "blocked"]


@app.post("/api/commander/tasks/{task_id}")
def commander_task_update(task_id: int, body: TaskUpdateBody,
                          authorization: str = Header(default=""),
                          request: Request = None):
    return platform_store.update_task(
        _token(authorization, request), task_id, body.status)


@app.get("/api/knowledge-graph")
def knowledge_graph(query: str = Query(default="", max_length=200),
                    authorization: str = Header(default=""),
                    request: Request = None):
    token = _token(authorization, request)
    data, deps = _platform_data(token)
    fg = _futureguard_payload(token)["predictions"]
    return _platform.knowledge_graph(
        data["incidents"], data["memories"], deps,
        predictions=fg, query=redact(query))


@app.get("/api/quality-watch")
def quality_watch(authorization: str = Header(default=""),
                  request: Request = None):
    token = _token(authorization, request)
    data, _deps = _platform_data(token)
    checks = platform_store.list_quality_checks(token)
    return _platform.quality_analysis(checks, data["incidents"],
                                      data["memories"])


class QualityCheckBody(Body):
    name: str = Field(min_length=1, max_length=120)
    status: Literal["pass", "fail", "degraded"]
    detail: str = Field(default="", max_length=2000)
    service: str = Field(default="", max_length=100)


@app.post("/api/quality-watch/checks")
def quality_check_record(body: QualityCheckBody,
                         authorization: str = Header(default=""),
                         request: Request = None):
    return platform_store.record_quality_check(
        _token(authorization, request), redact(body.name), body.status,
        redact(body.detail), redact(body.service))


@app.get("/api/futureguard/metrics")
def futureguard_metrics(authorization: str = Header(default=""),
                        request: Request = None):
    return platform_store.prediction_metrics(
        _token(authorization, request))


@app.get("/api/autopilot")
def autopilot_list(authorization: str = Header(default=""),
                   request: Request = None):
    token = _token(authorization, request)
    return {"module": "ATHRIX AUTOPILOT",
            "levels": _platform.AUTOPILOT_LEVELS,
            "cycle": _platform.autopilot_plan("observe")["cycle"],
            "runs": platform_store.list_autopilot_runs(token),
            "safety": _platform.autopilot_plan("observe")["safety"]}


class AutopilotRunBody(Body):
    level: Literal["observe", "recommend", "simulate",
                   "approved_execution", "emergency"] = "recommend"
    service: str = Field(default="", max_length=100)


@app.post("/api/autopilot/runs")
def autopilot_run_create(body: AutopilotRunBody,
                         authorization: str = Header(default=""),
                         request: Request = None):
    token = _token(authorization, request)
    data, deps = _platform_data(token)
    service = redact(body.service) or None
    plan = _platform.autopilot_plan(body.level, service)
    # Evidence per stage from real module outputs (analysis only;
    # execution steps stay gated behind approval).
    fg = _futureguard_payload(token)["predictions"]
    evidence = {
        "sentinel": f"{len(platform_store.list_security_events(token))} "
                    "recorded security event(s)",
        "recall": f"{len(data['memories'])} confirmed memor(ies) "
                  "available to Recall",
        "rootcause_dna": f"{len(_platform.rootcause_dna(data['incidents'], data['memories'], deps)['clusters'])} "
                         "root-cause cluster(s)",
        "knowledge_graph": f"{len(deps)} dependency edge(s) mapped",
        "futureguard": f"{len(fg)} predicted risk(s); top="
                       f"{fg[0]['risk_level'] if fg else 'none'}",
        "chaos_predictor": f"{len(_platform.chaos_scenarios(deps, data['incidents'], data['memories'])['scenarios'])} "
                           "scenario(s)",
        "digital_twin": "Isolated simulation available; no production "
                        "system touched",
        "deployment_guard": f"{len(platform_store.list_deployment_assessments(token))} "
                            "deployment assessment(s) recorded",
        "quality_watch": f"{len(platform_store.list_quality_checks(token))} "
                         "quality check(s) recorded",
        "commander": "Human approval gate before any execution",
        "self_heal": "Allowlisted reversible recovery only",
        "cost_guard": "Estimate from recorded/simulated observations, "
                      "labelled",
        "verify": "Engineer verifies actual result",
        "retain": "Retain only after human-confirmed outcome"}
    for step in plan["steps"]:
        step["evidence"] = evidence.get(step["module"], "")
    run = platform_store.create_autopilot_run(
        token, body.level, service, plan["steps"])
    return {**plan, "run": run}


@app.get("/api/autopilot/runs/{run_id}")
def autopilot_run_get(run_id: int,
                      authorization: str = Header(default=""),
                      request: Request = None):
    return platform_store.get_autopilot_run(
        _token(authorization, request), run_id)


class AutopilotApproveBody(Body):
    approved: bool


@app.post("/api/autopilot/runs/{run_id}/approve")
def autopilot_run_approve(run_id: int, body: AutopilotApproveBody,
                          authorization: str = Header(default=""),
                          request: Request = None):
    token = _token(authorization, request)
    if body.approved:
        # Phase 4 governance: policy may raise required role /
        # approvals count; enforced here, not advisory.
        try:
            policies = enterprise_store.list_policies(token)
        except Exception:
            policies = []
        policy = next((x for x in policies
                       if x.get("action") == "autopilot_approve"),
                      None)
        if policy:
            rank = {"viewer": 0, "member": 1, "lead": 2,
                    "engineering_lead": 2, "admin": 3, "owner": 4}
            access = store.session_access(token) or {}
            need = rank.get(policy.get("required_role") or "admin", 3)
            if rank.get(access.get("role"), 0) < need:
                raise HTTPException(
                    403, "Governance policy requires role "
                         f"{policy.get('required_role')} to approve")
            required = int(policy.get("approvals_required") or 1)
            if required > 1:
                me = store.me(token)["user"]["email"]
                votes = set()
                try:
                    for a in store.list_audit(
                            token, limit=500)["items"]:
                        if (a.get("action")
                                == "autopilot_approval_vote"
                                and f"run={run_id} " in
                                (a.get("detail") or "")):
                            votes.add(a.get("actor_email"))
                except Exception:
                    pass
                votes.add(me)
                store.audit_event(
                    token, "autopilot_approval_vote",
                    f"run={run_id} approvals={len(votes)}/{required}")
                if len(votes) < required:
                    return {"status": "pending_approvals",
                            "approvals": len(votes),
                            "approvals_required": required,
                            "run_id": run_id}
    return platform_store.approve_autopilot_run(
        token, run_id, body.approved)


class AutopilotStepBody(Body):
    module: str = Field(min_length=1, max_length=60)
    evidence: str = Field(default="", max_length=2000)
    verification: str = Field(default="", max_length=2000)



def _execute_autopilot_stage(token, run, module):
    """Phase 3: stages perform actual operations; evidence is
    generated server-side from real module outputs, never caller
    text. Raises on failure (step recorded failed, not completed).
    Chain: Sentinel->Incident->Recall->Rootcause->FutureGuard->KG->
    Trust->Twin->Approval(commander)->Self-Heal->Quality(verify)->
    Retain. Retain requires verify passed first."""
    data, deps = _platform_data(token)
    service = run.get("service") or ""
    incidents, memories = data["incidents"], data["memories"]
    open_inc = [i for i in incidents
                if i.get("status") not in ("resolved", "closed")]
    if module == "sentinel":
        events = platform_store.list_security_events(token)
        return (f"Sentinel scan: {len(events)} recorded security "
                f"event(s), {len(open_inc)} open incident(s)",
                "Sentinel overview computed from audit/sessions/alerts")
    if module == "recall":
        org_id = (data.get("organisation") or {}).get("id")
        provider = get_provider(memories, org_id)
        try:
            _provider_guard(provider)
            hits = provider.recall(
                f"{service} incident fix outcome".strip(),
                service=service or None, limit=5)
            _record_provider(provider, True)
        finally:
            _close_provider(provider)
        label = ("Hindsight" if provider.is_hindsight
                 else "MOCK memory (not Hindsight)")
        return (f"Recall via {label}: {len(hits)} hit(s) from "
                f"{len(memories)} stored memor(ies)",
                "Provider recall executed server-side")
    if module == "rootcause_dna":
        rc = _platform.rootcause_dna(incidents, memories, deps)
        return (f"Rootcause DNA: {len(rc['clusters'])} cluster(s) "
                f"over {len(incidents)} incident(s)",
                "Cluster analysis executed")
    if module == "knowledge_graph":
        fg = _futureguard_payload(token)["predictions"]
        kg = _platform.knowledge_graph(incidents, memories, deps,
                                       predictions=fg)
        nodes = len(kg.get("nodes", []))
        return (f"Knowledge Graph: {nodes} node(s), {len(deps)} "
                "dependency edge(s)", "Graph built from live records")
    if module == "futureguard":
        fg = _futureguard_payload(token)["predictions"]
        return (f"FutureGuard: {len(fg)} predicted risk(s); top="
                f"{fg[0]['risk_level'] if fg else 'none'}",
                "Predictions computed from current records")
    if module == "chaos_predictor":
        cs = _platform.chaos_scenarios(deps, incidents, memories)
        return (f"Chaos Predictor: {len(cs['scenarios'])} scenario(s)",
                "Scenarios derived from dependency graph")
    if module == "digital_twin":
        twin = _platform.twin_model(deps, incidents, memories)
        return (f"Digital Twin model: {len(twin.get('services', []))} "
                "service(s) modelled; no production system touched",
                "Isolated model computed")
    if module == "deployment_guard":
        rows = platform_store.list_deployment_assessments(token)
        fg = _futureguard_payload(token)["predictions"]
        return (f"Deployment Guard: {len(rows)} assessment(s); "
                f"FutureGuard risks linked: {len(fg)}",
                "Recent-change assessments reviewed")
    if module == "quality_watch":
        checks = platform_store.list_quality_checks(token)
        qa = _platform.quality_analysis(checks, incidents, memories)
        return (f"Quality Watch: {len(checks)} check(s) recorded; "
                f"analysis keys={sorted(qa)[:4]}",
                "Quality analysis executed")
    if module == "commander":
        if run["status"] != "approved":
            raise HTTPException(409, "Commander gate: run is not "
                                     "approved")
        return ("Commander: human approval recorded for this run",
                "Approval verified in backend state")
    if module == "self_heal":
        # Approved workflow only; allowlisted reversible recheck.
        status = _selfheal_status(token)
        detail = f"recheck_health: state={status['state']}"
        store.audit_and_notify(
            token, "autopilot_selfheal", detail,
            kind="selfheal_recovery",
            title=f"Autopilot Self-Heal (approved run "
                  f"{run['id']}): {detail}")
        return (f"Self-Heal allowlisted recheck executed: "
                f"state={status['state']}, "
                f"reasons={status.get('reasons', [])}",
                "Recovery action audited; reversible/bounded")
    if module == "cost_guard":
        rows = platform_store.list_costs(token)
        ca = _platform.cost_analysis(rows)
        return (f"Cost Guard: {len(rows)} recorded observation(s); "
                "simulated billing labelled, not real spend",
                "Cost analysis executed")
    if module == "verify":
        # Quality Watch verification gate before retain.
        status = _selfheal_status(token)
        ok = status["state"] in ("Healthy", "Degraded")
        platform_store.record_quality_check(
            token, f"autopilot-run-{run['id']}-verify",
            "pass" if ok else "fail",
            f"selfheal state={status['state']} reasons="
            f"{status.get('reasons', [])}", service)
        if not ok:
            raise HTTPException(
                409, f"Verification failed: system state is "
                     f"{status['state']}; recovery not verified, "
                     "retain blocked")
        return (f"Verify: Quality Watch check recorded pass; "
                f"system state={status['state']}",
                "Recovery verified before retain")
    if module == "retain":
        steps = {st["module"]: st for st in run["steps"]}
        if steps.get("verify", {}).get("status") != "verified":
            raise HTTPException(
                409, "Retain blocked: verify stage has not passed")
        org_id = (data.get("organisation") or {}).get("id")
        memory = {
            "id": f"autopilot-run-{run['id']}",
            "arc": f"autopilot-{run['id']}",
            "service": service or "platform",
            "title": f"Autopilot run {run['id']} outcome",
            "symptoms": "Approved orchestration run completed",
            "fix_attempted": "Allowlisted Self-Heal recheck",
            "outcome": "verified",
            "outcome_state": "verified_successful",
            "evidence": steps["verify"].get("evidence", ""),
            "confirmed_at": now_iso(),
            "source": "autopilot", "simulated": False,
            "occurred_at": now_iso()}
        retained, queued, retain = _retain_learning(token, memory,
                                                   org_id)
        label = ("Hindsight" if retain.get("is_hindsight")
                 else "MOCK memory (not Hindsight)")
        return (f"Retain via {label}: retained={retained} "
                f"queued={queued}",
                "Outcome retained only after verification")
    raise HTTPException(404, f"Unknown autopilot stage: {module}")


@app.post("/api/autopilot/runs/{run_id}/steps/complete")
def autopilot_step_complete(run_id: int, body: AutopilotStepBody,
                            authorization: str = Header(default=""),
                            request: Request = None):
    token = _token(authorization, request)
    run = platform_store.get_autopilot_run(token, run_id)
    if run["status"] != "approved":
        # SEC-03 (store also enforces): no execution pre-approval.
        raise HTTPException(
            409, "Autopilot run must be approved before steps can "
                 "complete.")
    try:
        evidence, verification = _execute_autopilot_stage(
            token, run, body.module)
    except HTTPException as e:
        if e.status_code >= 409:
            platform_store.fail_autopilot_step(
                token, run_id, body.module, str(e.detail))
        raise
    except Exception as e:
        platform_store.fail_autopilot_step(
            token, run_id, body.module,
            f"{type(e).__name__}: stage execution failed")
        raise HTTPException(
            502, f"Autopilot stage {body.module} failed and was "
                 "recorded failed (not completed).")
    if body.evidence:
        evidence += (" | operator note (not proof): "
                     + redact(body.evidence)[:300])
    return platform_store.complete_autopilot_step(
        token, run_id, body.module, evidence, verification)



# ---- enterprise expansion: Trust/Governance/Shadow/Disaster/GameDay/
# Business/Drift/Router/Connect/TimeMachine/Learning (schema v7) ----
from . import enterprise as _ent
from .enterprise_store import EnterpriseStore as _EnterpriseStore

enterprise_store = _EnterpriseStore(store)


def _safe_audit(token):
    try:
        return store.list_audit(token, limit=20)["items"]
    except Exception:
        return []


class TrustDecisionIn(Body):
    recommendation: str = Field(min_length=3, max_length=2000)
    service: str = Field(default="", max_length=200)



# SEC-04: typed bodies (extra=forbid via Body) for every enterprise /
# final-trust endpoint; free text is redacted before storage in
# enterprise_store and at these routes.
class TrustOutcomeIn(Body):
    outcome: str = Field(default="", max_length=500)


class GovernancePolicyIn(Body):
    action: str = Field(default="autopilot_approve", max_length=100)
    required_role: str = Field(default="admin", max_length=50)
    approvals_required: int = Field(default=1, ge=1, le=10)


class ShadowIn(Body):
    service: str = Field(default="", max_length=200)
    recommendation: str = Field(default="", max_length=2000)
    risk_level: str = Field(default="Medium", max_length=50)


class ShadowEvaluateIn(Body):
    evaluation: Literal["correct", "incorrect", "missed",
                        "false_alarm", "unsafe"] = "correct"
    outcome_note: str = Field(default="", max_length=1000)


class DisasterBackupIn(Body):
    location: str = Field(default="", max_length=500)
    size_bytes: int | None = Field(default=None, ge=0)
    integrity: str = Field(default="unknown", max_length=50)
    encrypted: bool = False


class GameDayIn(Body):
    kind: str = Field(default="database", max_length=50)
    service: str = Field(default="", max_length=200)


class GameDayCompleteIn(Body):
    answers: dict[str, bool] = Field(default={})


class BusinessProfileIn(Body):
    service: str = Field(default="", max_length=200)
    business_function: str = Field(default="", max_length=500)
    hourly_value_estimate: float | None = Field(default=None, ge=0)
    currency: str = Field(default="USD", max_length=10)


class DriftIn(Body):
    component: str = Field(default="", max_length=200)
    expected: str = Field(default="", max_length=500)
    observed: str = Field(default="", max_length=500)


class RouterIn(Body):
    task_type: str = Field(default="assist", max_length=50)
    sensitivity: str = Field(default="internal", max_length=50)


class ConnectIn(Body):
    provider: str = Field(default="", max_length=100)
    kind: str = Field(default="webhook", max_length=50)


class MemoryCorrectionIn(Body):
    incident_id: int | None = None
    original_belief: str = Field(default="", max_length=1000)
    corrected_belief: str = Field(default="", max_length=1000)
    reason: str = Field(default="", max_length=1000)


class GlobalImportIn(Body):
    kind: Literal["incident", "postmortem", "runbook", "deployment",
                  "recovery", "lesson", "service_doc"] = "postmortem"
    title: str = Field(default="", max_length=200)
    content: str = Field(default="", max_length=4000)


class DemoStartIn(Body):
    pass


class DemoControlIn(Body):
    action: Literal["pause", "resume", "reset", "replay", "advance"]

class TrustChallengeIn(Body):
    note: str = Field(default="", max_length=2000)
    revised_recommendation: str = Field(default="", max_length=2000)


@app.get("/api/trust")
def trust_dashboard(authorization: str = Header(default=""), request: Request = None):
    token = _token(authorization, request)
    decisions = enterprise_store.list_decisions(token)
    counts = {}
    for d in decisions:
        counts[d["status"]] = counts.get(d["status"], 0) + 1
    return {"decisions": decisions, "counts": counts,
            "note": "Evidence-backed decisions; citations are stored "
                    "incident IDs, never invented."}


@app.post("/api/trust/decisions", status_code=201)
def trust_create(body: TrustDecisionIn, authorization: str = Header(default=""), request: Request = None):
    token = _token(authorization, request)
    evidence = _ent.trust_evidence(redact(body.recommendation), redact(body.service),
                                   _bootstrap(token)["memories"])
    return enterprise_store.create_decision(
        token, redact(body.recommendation), redact(body.service), evidence)


@app.post("/api/trust/decisions/{decision_id}/challenge")
def trust_challenge(decision_id: int,
                    body: TrustChallengeIn, authorization: str = Header(default=""), request: Request = None):
    token = _token(authorization, request)
    try:
        return enterprise_store.challenge_decision(
            token, decision_id, redact(body.note), redact(body.revised_recommendation))
    except LookupError:
        raise HTTPException(404, "decision not found")


@app.post("/api/trust/decisions/{decision_id}/outcome")
def trust_outcome(decision_id: int, body: TrustOutcomeIn, authorization: str = Header(default=""), request: Request = None):
    token = _token(authorization, request)
    try:
        return enterprise_store.decide_outcome(
            token, decision_id, redact(body.outcome))
    except LookupError:
        raise HTTPException(404, "decision not found")


@app.get("/api/governance")
def governance_overview(authorization: str = Header(default=""), request: Request = None):
    token = _token(authorization, request)
    audit = _safe_audit(token)
    return {"policies": enterprise_store.list_policies(token),
            "roles": ["owner", "admin", "member"],
            "approval_levels": ["engineer", "lead", "admin",
                                "multi-approval"],
            "recent_audit": audit,
            "retention": "Retention purge is dry-run by default; "
                         "exports are audited.",
            "note": "No compliance certification is claimed."}


@app.post("/api/governance/policies")
def governance_policy(body: GovernancePolicyIn, authorization: str = Header(default=""), request: Request = None):
    token = _token(authorization, request)
    return enterprise_store.upsert_policy(
        token, redact(body.action) or "autopilot_approve",
        redact(body.required_role), body.approvals_required)


@app.get("/api/shadow")
def shadow_overview(authorization: str = Header(default=""), request: Request = None):
    token = _token(authorization, request)
    observations = enterprise_store.list_shadow(token)
    evaluated = [o for o in observations if o["evaluation"] != "pending"]
    correct = sum(1 for o in evaluated if o["evaluation"] == "correct")
    return {"observations": observations,
            "modes": ["Observe", "Recommend", "Simulate",
                      "Human-Approved", "Restricted Policy"],
            "production_execution": "disabled in Shadow Mode",
            "accuracy_on_evaluated": (correct / len(evaluated)
                                      if evaluated else None),
            "evaluated": len(evaluated)}


@app.post("/api/shadow/observations", status_code=201)
def shadow_create(body: ShadowIn, authorization: str = Header(default=""), request: Request = None):
    token = _token(authorization, request)
    return enterprise_store.create_shadow(
        token, redact(body.service), redact(body.recommendation),
        redact(body.risk_level))


@app.post("/api/shadow/observations/{shadow_id}/evaluate")
def shadow_evaluate(shadow_id: int, body: ShadowEvaluateIn, authorization: str = Header(default=""), request: Request = None):
    token = _token(authorization, request)
    try:
        return enterprise_store.evaluate_shadow(
            token, shadow_id, body.evaluation, redact(body.outcome_note))
    except LookupError:
        raise HTTPException(404, "observation not found")


@app.get("/api/disaster-shield")
def disaster_overview(authorization: str = Header(default=""), request: Request = None):
    token = _token(authorization, request)
    backups = enterprise_store.list_backups(token)
    tests = enterprise_store.list_restore_tests(token)
    return {"backups": backups, "restore_tests": tests,
            "objectives": {"rto": "set by organisation",
                           "rpo": "set by organisation"},
            "recoverable_claim": bool(tests and tests[0]["result"] == "passed"),
            "note": "Recoverability is claimed only after a passed "
                    "isolated restore test, never because a file exists."}


@app.post("/api/disaster-shield/backups", status_code=201)
def disaster_backup(body: DisasterBackupIn, authorization: str = Header(default=""), request: Request = None):
    token = _token(authorization, request)
    return enterprise_store.record_backup(
        token, redact(body.location), body.size_bytes,
        redact(body.integrity), body.encrypted)


@app.post("/api/disaster-shield/restore-tests")
def disaster_restore_test(authorization: str = Header(default=""), request: Request = None):
    """Real isolated restore test: backup current DB to a temp file,
    open it, run SQLite integrity_check, delete it. Never touches
    the live database."""
    import os as _os
    import sqlite3 as _sqlite3
    import tempfile as _tempfile
    import time as _time
    token = _token(authorization, request)
    started = _time.monotonic()
    fd, path = _tempfile.mkstemp(suffix="-athrix-restore-test.db")
    _os.close(fd)
    try:
        store.backup_to(path, force=True)
        conn = _sqlite3.connect("file:%s?mode=ro" % path, uri=True)
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
        tables = conn.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table'"
        ).fetchone()[0]
        conn.close()
        result = "passed" if integrity == "ok" else "failed"
        detail = "Isolated restore verified %d tables." % tables
    except Exception as exc:  # recorded honestly, not hidden
        result, integrity, detail = "failed", "error", str(exc)[:300]
    finally:
        try:
            _os.unlink(path)
        except OSError:
            pass
    duration = int((_time.monotonic() - started) * 1000)
    return enterprise_store.record_restore_test(
        token, result, integrity, duration, detail)


@app.get("/api/game-day")
def gameday_overview(authorization: str = Header(default=""), request: Request = None):
    token = _token(authorization, request)
    return {"sessions": enterprise_store.list_gameday(token),
            "kinds": ["database", "network", "api", "deployment",
                      "resource", "queue", "security", "cascade",
                      "failed_recovery"],
            "note": "Simulated training only; never production chaos."}


@app.post("/api/game-day/sessions", status_code=201)
def gameday_create(body: GameDayIn, authorization: str = Header(default=""), request: Request = None):
    token = _token(authorization, request)
    kind = redact(body.kind)
    service = redact(body.service)
    scenario = _ent.gameday_scenario(kind, service, _bootstrap(token)["memories"])
    session = enterprise_store.create_gameday(
        token, scenario["scenario"], service)
    return {**session, "scenario_detail": scenario}


@app.post("/api/game-day/sessions/{session_id}/complete")
def gameday_complete(session_id: int, body: GameDayCompleteIn, authorization: str = Header(default=""), request: Request = None):
    token = _token(authorization, request)
    evaluation = _ent.evaluate_gameday(body.answers or {})
    try:
        return enterprise_store.complete_gameday(
            token, session_id, evaluation)
    except LookupError:
        raise HTTPException(404, "session not found")


@app.get("/api/business-impact")
def business_impact_view(authorization: str = Header(default=""), request: Request = None):
    token = _token(authorization, request)
    incidents = _bootstrap(token)["incidents"]
    return _ent.business_impact(
        incidents, enterprise_store.list_business_profiles(token),
        store.list_dependencies(token)["items"])


@app.post("/api/business-impact/profiles")
def business_profile(body: BusinessProfileIn, authorization: str = Header(default=""), request: Request = None):
    token = _token(authorization, request)
    return enterprise_store.upsert_business_profile(
        token, redact(body.service), redact(body.business_function),
        body.hourly_value_estimate, redact(body.currency))


@app.get("/api/drift-watch")
def drift_overview(authorization: str = Header(default=""), request: Request = None):
    token = _token(authorization, request)
    memories = _bootstrap(token)["memories"]
    return {"observations": [_ent.drift_assessment(o, memories)
                             for o in enterprise_store.list_drift(token)],
            "note": "Baseline vs authorised observations; corrections "
                    "need human approval."}


@app.post("/api/drift-watch/observations", status_code=201)
def drift_create(body: DriftIn, authorization: str = Header(default=""), request: Request = None):
    token = _token(authorization, request)
    obs = enterprise_store.record_drift(
        token, redact(body.component), redact(body.expected),
        redact(body.observed))
    return _ent.drift_assessment(obs, _bootstrap(token)["memories"])


@app.get("/api/router")
def router_overview(authorization: str = Header(default=""), request: Request = None):
    token = _token(authorization, request)
    return {"decisions": enterprise_store.list_router_decisions(token),
            "task_types": sorted(_ent.TASK_ROUTES),
            "llm_configured": bool(os.environ.get("GROQ_API_KEY")),
            "note": "Keys stay server-side; Hindsight remains the "
                    "persistent memory source regardless of LLM."}


@app.post("/api/router/route")
def router_route(body: RouterIn, authorization: str = Header(default=""), request: Request = None):
    token = _token(authorization, request)
    task = redact(body.task_type)
    sensitivity = redact(body.sensitivity)
    decision = _ent.route_task(task, sensitivity,
                               bool(os.environ.get("GROQ_API_KEY")))
    return enterprise_store.record_router_decision(
        token, task, decision, sensitivity)


@app.get("/api/connect")
def connect_overview(authorization: str = Header(default=""), request: Request = None):
    token = _token(authorization, request)
    return {"integrations": enterprise_store.list_integrations(token),
            "supported_kinds": ["github", "ci_cd", "monitoring",
                                "logging", "alerting", "notification",
                                "billing", "issue_tracking", "webhook"],
            "note": "No integration is claimed working until a real "
                    "authorised test succeeds. Webhook ingestion with "
                    "API keys already works via /api/ingest."}


@app.post("/api/connect/integrations", status_code=201)
def connect_register(body: ConnectIn, authorization: str = Header(default=""), request: Request = None):
    token = _token(authorization, request)
    return enterprise_store.register_integration(
        token, redact(body.provider), redact(body.kind))


@app.post("/api/connect/integrations/{integration_id}/disconnect")
def connect_disconnect(integration_id: int, authorization: str = Header(default=""), request: Request = None):
    token = _token(authorization, request)
    try:
        return enterprise_store.disconnect_integration(
            token, integration_id)
    except LookupError:
        raise HTTPException(404, "integration not found")


@app.get("/api/time-machine/{incident_id}")
def time_machine(incident_id: int, authorization: str = Header(default=""), request: Request = None):
    token = _token(authorization, request)
    data = _bootstrap(token)
    incident = next((i for i in data["incidents"]
                     if i.get("id") == incident_id), None)
    if incident is None:
        raise HTTPException(404, "incident not found")
    memories = data["memories"]
    prior = [m for m in memories
             if (m.get("incident_id") or 0) < incident_id
             and (m.get("service") or "").lower()
             == (incident.get("service") or "").lower()]
    later = [m for m in memories
             if (m.get("incident_id") or 0) > incident_id
             and (m.get("service") or "").lower()
             == (incident.get("service") or "").lower()]
    return {
        "incident": incident,
        "timeline": [t for t in data.get("timeline", []) if t.get("incident_id") == incident_id],
        "known_then": {"prior_incidents_for_service": len(prior),
                       "note": "Only memories recorded before this "
                               "incident count as known then."},
        "learned_later": {"later_incidents_for_service": len(later)},
        "recommendation_then_vs_today": (
            "Today ATHRIX also knows %d later incident(s) for this "
            "service; history is not rewritten." % len(later)),
        "lessons": ["Check failed/temporary fixes before repeating them.",
                    "Record the confirmed outcome so the next replay "
                    "is evidence-based."],
    }


@app.get("/api/learning-score")
def learning_score_view(authorization: str = Header(default=""), request: Request = None):
    token = _token(authorization, request)
    incidents = _bootstrap(token)["incidents"]
    scores = [s["score"] for s in enterprise_store.list_gameday(token)
              if s.get("score") is not None]
    return _ent.learning_score(
        incidents, platform_store.list_predictions(token), scores,
        enterprise_store.list_shadow(token))



# ---- Central Intelligence Orchestrator (final integration) ----
@app.get("/api/orchestrator")
def orchestrator_status(authorization: str = Header(default=""),
                        request: Request = None):
    token = _token(authorization, request)
    data, deps = _platform_data(token)
    fg = _futureguard_payload(token)["predictions"]
    return {
        "orchestrator": "ATHRIX Central Intelligence Orchestrator",
        "workflow": ["Detect", "Recall", "Investigate root cause",
                     "Predict downstream impact", "Simulate safe recovery",
                     "Verify evidence", "Request approval",
                     "Execute authorised recovery", "Verify health",
                     "Retain confirmed outcome"],
        "shared_memory": "Hindsight Retain/Recall/Reflect when configured; "
                         "bannered mock otherwise — never relabelled.",
        "modules": {
            "sentinel_events": len(platform_store.list_security_events(token)),
            "memories": len(data["memories"]),
            "incidents": len(data["incidents"]),
            "futureguard_predictions": len(fg),
            "dependency_edges": len(deps),
            "autopilot_runs": len(platform_store.list_autopilot_runs(token)),
            "trust_decisions": len(enterprise_store.list_decisions(token)),
            "shadow_observations": len(enterprise_store.list_shadow(token)),
        },
        "safety": "Human approval for high-impact actions; allowlisted "
                  "reversible recovery only; simulations isolated.",
    }


class OrchestratorDemoBody(Body):
    service: str = Field(default="Payments", max_length=100)


@app.post("/api/orchestrator/demo-run")
def orchestrator_demo_run(body: OrchestratorDemoBody,
                          authorization: str = Header(default=""),
                          request: Request = None):
    """One polished end-to-end Autopilot demo trace: Detect -> Recall ->
    Investigate -> Predict -> Simulate -> Verify evidence -> approval
    gate. Stops at the human approval gate; executes nothing."""
    token = _token(authorization, request)
    service = redact(body.service) or "Payments"
    data, deps = _platform_data(token)
    memories = data["memories"]
    related = [m for m in memories
               if (m.get("service") or "").lower() == service.lower()]
    fg = [p for p in _futureguard_payload(token)["predictions"]
          if (p.get("service") or "").lower() == service.lower()]
    twin = _platform.twin_simulate(deps, data["incidents"], memories,
                                   service, "service_down")
    trust = _ent.trust_evidence(
        "Apply the confirmed fix for %s; avoid failed/temporary fixes"
        % service, service, memories)
    decision = enterprise_store.create_decision(
        token, trust["recommendation"], service, trust)
    shadow = enterprise_store.create_shadow(
        token, service, trust["recommendation"],
        fg[0]["risk_level"] if fg else "Medium")
    plan = _platform.autopilot_plan("simulate", service)
    run = platform_store.create_autopilot_run(
        token, "simulate", service, plan["steps"])
    trace = [
        {"stage": "Detect", "evidence": "%d stored incident(s) for %s"
         % (len([i for i in data["incidents"]
                 if (i.get("service") or "").lower() == service.lower()]),
            service)},
        {"stage": "Recall", "evidence": "%d memor(ies) for %s; "
         "failed/temporary fixes are remembered, not repeated"
         % (len(related), service)},
        {"stage": "Investigate root cause",
         "evidence": "%d root-cause cluster(s)"
         % len(_platform.rootcause_dna(data["incidents"], memories,
                                       deps)["clusters"])},
        {"stage": "Predict downstream impact",
         "evidence": fg[0]["risk_level"] + " risk predicted"
         if fg else "No FutureGuard prediction for this service"},
        {"stage": "Simulate safe recovery",
         "evidence": "Digital Twin (isolated): %d potentially affected "
         "service(s)" % len(twin["after"]["potentially_affected"])},
        {"stage": "Verify evidence",
         "evidence": "Trust decision #%d, confidence %s, citations are "
         "stored incident IDs" % (decision["id"], trust["confidence"])},
        {"stage": "Request approval",
         "evidence": "Autopilot run #%d stops at the human approval "
         "gate; Shadow observation #%d records the would-have action"
         % (run["id"], shadow["id"])},
        {"stage": "Execute authorised recovery",
         "evidence": "Not executed in demo — requires human approval"},
        {"stage": "Verify health",
         "evidence": "Engineer verifies after approved recovery"},
        {"stage": "Retain confirmed outcome",
         "evidence": "Retain only after human-confirmed outcome"},
    ]
    return {"demo": True, "service": service, "trace": trace,
            "autopilot_run_id": run["id"],
            "trust_decision_id": decision["id"],
            "shadow_observation_id": shadow["id"],
            "note": "Demo trace from real stored records; simulated "
                    "stages labelled; nothing executed."}



# ---- Final Trust Upgrade: Memory Governance / Zero Trust /
# Uncertainty / Global Intelligence / Offline / Trust Report / Demo ----
DEMO_STEPS = [
    ("Sentinel", "Suspicious auth pattern flagged (simulated)"),
    ("Recall", "Hindsight/mock-labelled recall of past Payments incidents"),
    ("Rootcause DNA", "Recurring connection-leak hypothesis with evidence"),
    ("Knowledge Graph", "Checkout depends on Payments; blast radius mapped"),
    ("FutureGuard", "WHAT COULD BREAK NEXT? Payments risk predicted"),
    ("Chaos Predictor", "Pool-exhaustion scenario suggested for simulation"),
    ("Digital Twin", "Isolated simulation; no production touched"),
    ("Trust", "Evidence-backed recommendation; failed fixes cited"),
    ("Uncertainty", "Confidence category shown; missing evidence named"),
    ("Commander", "Tasks and ownership prepared"),
    ("Approval", "Human approval gate — demo pauses for the engineer"),
    ("Self-Heal", "Simulated allowlisted recovery only"),
    ("Quality Watch", "Verification checks recorded"),
    ("Retain", "Confirmed outcome retained as a lesson (simulated demo)"),
]


def _org_id(token):
    with store._connect() as conn:
        return store._user(conn, token)["organisation_id"]


def _require_admin(token):
    with store._connect() as conn:
        user = store._user(conn, token)
    store._require_role(user, ("owner", "admin"))
    return user


@app.get("/api/memory-governance")
def memory_governance(authorization: str = Header(default=""),
                      request: Request = None):
    token = _token(authorization, request)
    data = _bootstrap(token)
    memories = data["memories"]
    categories = {
        "incidents": len(memories),
        "successful_fixes": sum(1 for m in memories
                                if m.get("outcome_state")
                                == "verified_successful"),
        "failed_or_temporary": sum(1 for m in memories
                                   if m.get("outcome_state")
                                   in ("failed", "temporary")),
        "simulated_seed": sum(1 for m in memories if m.get("simulated")),
    }
    with store._connect() as conn:
        corrections = [dict(r) for r in conn.execute(
            "SELECT * FROM memory_corrections WHERE organisation_id=?"
            " ORDER BY id DESC LIMIT 50", (_org_id(token),))]
    return {"categories": categories, "corrections": corrections,
            "provenance": "Every memory carries source incident, outcome "
                          "state and simulated flag.",
            "retention": "Org retention policy; purge dry-run by default.",
            "deletion": "Deletion is applied locally; Hindsight deletion "
                        "is never promised where the provider does not "
                        "confirm it.",
            "history_rule": "History is never silently modified; "
                            "corrections keep original vs corrected belief.",
            "cross_org_retrieval": "disabled — organisation isolation "
                                   "enforced on every request"}


@app.post("/api/memory-governance/corrections", status_code=201)
def memory_correction(body: MemoryCorrectionIn,
                      authorization: str = Header(default=""),
                      request: Request = None):
    token = _token(authorization, request)
    user = _require_admin(token)
    from .stores import now_iso as _now
    with store._connect(write=True) as conn:
        cur = conn.execute(
            "INSERT INTO memory_corrections (organisation_id, incident_id,"
            " original_belief, corrected_belief, reason, created_by,"
            " created_at) VALUES (?,?,?,?,?,?,?)",
            (user["organisation_id"], body.incident_id,
             redact(body.original_belief),
             redact(body.corrected_belief),
             redact(body.reason),
             user["id"], _now()))
        return {"id": cur.lastrowid, "status": "correction_recorded",
                "original_preserved": True}


@app.get("/api/zero-trust")
def zero_trust(authorization: str = Header(default=""),
               request: Request = None):
    token = _token(authorization, request)
    _require_admin(token)
    shield = _shield_status(token)
    return {"posture": {
                "rbac": "owner/admin/member enforced in backend",
                "org_boundary": "every query organisation-scoped",
                "sessions": "HttpOnly SameSite=Strict, revocable, "
                            "24h expiry, max 5",
                "api_keys": "hashed, scoped, rotatable, revocable",
                "mfa": "TOTP available; org can require it",
                "sso": "OIDC auth-code+PKCE, off by default",
                "secrets": "server-side only; never in JS/responses/logs",
                "audit": "login/config/approval/export events recorded"},
            "shield_alerts": shield.get("security_alerts", []),
            "note": "Zero Trust posture from implemented controls; no "
                    "certification claimed."}


@app.get("/api/uncertainty")
def uncertainty(authorization: str = Header(default=""),
                request: Request = None):
    token = _token(authorization, request)
    data, deps = _platform_data(token)
    services = {}
    for m in data["memories"]:
        svc = m.get("service") or "unknown"
        services.setdefault(svc, []).append(m)
    classified = []
    for svc, mems in sorted(services.items()):
        worked = sum(1 for m in mems
                     if m.get("outcome_state") == "verified_successful")
        failed = sum(1 for m in mems
                     if m.get("outcome_state") in ("failed", "temporary"))
        if worked and failed:
            category = "Conflicting evidence"
        elif worked >= 2:
            category = "Strong evidence"
        elif mems:
            category = "Insufficient evidence"
        else:
            category = "No relevant history"
        classified.append({
            "service": svc, "category": category,
            "memories": len(mems), "worked": worked, "failed": failed,
            "would_improve": "More confirmed outcomes and current "
                             "telemetry for this service."})
    fg = _futureguard_payload(token)["predictions"]
    low = [p for p in fg if p.get("risk_level") in ("Low", "Medium")]
    return {"services": classified,
            "low_confidence_predictions": len(low),
            "categories": ["Strong evidence", "Conflicting evidence",
                           "Insufficient evidence", "No relevant history",
                           "Low-confidence prediction"],
            "note": "No arbitrary percentages; model confidence is "
                    "separate from measured performance."}


@app.get("/api/global-intelligence")
def global_intelligence(authorization: str = Header(default=""),
                        request: Request = None):
    token = _token(authorization, request)
    with store._connect() as conn:
        imports = [dict(r) for r in conn.execute(
            "SELECT * FROM knowledge_imports WHERE organisation_id=?"
            " ORDER BY id DESC LIMIT 50", (_org_id(token),))]
    return {"imports": imports,
            "cross_company_sharing": "disabled — not implemented. "
            "Privacy/anonymisation not demonstrated, so sharing stays "
            "off; no automatic sharing, no cross-org retrieval.",
            "import_rule": "Imports are validated, secret-redacted and "
                           "classified locally before any Retain."}


@app.post("/api/global-intelligence/imports", status_code=201)
def global_import(body: GlobalImportIn, authorization: str = Header(default=""),
                  request: Request = None):
    token = _token(authorization, request)
    _require_admin(token)
    from .stores import now_iso as _now
    kind = body.kind
    content = redact(body.content)
    classification = ("contains_failed_fix" if "failed" in content.lower()
                      else "general_knowledge")
    with store._connect(write=True) as conn:
        cur = conn.execute(
            "INSERT INTO knowledge_imports (organisation_id, kind, title,"
            " classification, redacted_excerpt, created_at)"
            " VALUES (?,?,?,?,?,?)",
            (_org_id(token), kind,
             redact(body.title), classification,
             content[:500], _now()))
        return {"id": cur.lastrowid, "classification": classification,
                "status": "validated_local_only",
                "shared": False}


@app.get("/api/offline-resilience")
def offline_resilience(authorization: str = Header(default=""),
                       request: Request = None):
    token = _token(authorization, request)
    with store._connect() as conn:
        pending = conn.execute(
            "SELECT COUNT(*) FROM outbox WHERE organisation_id=?"
            " AND status='pending'", (_org_id(token),)).fetchone()[0]
    status = _service_status()
    return {"memory_mode": status.get("memory_mode"),
            "is_hindsight": status.get("memory_mode") == "hindsight",
            "outbox_pending": pending,
            "local_intake": "preserved locally when provider is down",
            "queue": "bounded retry with backoff; duplicates prevented "
                     "by idempotency keys",
            "states": ["local", "queued", "remote-confirmed"],
            "note": "Offline/mock is never presented as real Hindsight."}


def _trust_report(token):
    data = _bootstrap(token)
    return {
        "title": "ATHRIX Customer Trust Report",
        "version": VERSION,
        "generated_at": datetime.now().astimezone().isoformat(),
        "scope": "Implemented controls and test evidence; planned items "
                 "labelled. No certification, compliance or pen-test "
                 "claim unless independently performed.",
        "architecture": "FastAPI + SQLite (schema v8, 49 tables) + "
                        "Hindsight memory when configured; formal UI.",
        "memory": "%d stored memories; Retain/Recall/Reflect; mock "
                  "bannered, never relabelled." % len(data["memories"]),
        "security": "SHIELD + SENTINEL + Zero Trust RBAC, MFA, OIDC SSO "
                    "(off by default), hashed API keys, audit, CSRF, "
                    "CSP, tenant isolation.",
        "recovery": "SELF-HEAL allowlisted recovery, circuit breaker, "
                    "Disaster Shield isolated restore tests.",
        "autopilot": "Human approval gate; no unrestricted autonomy.",
        "limitations": ["Single-instance SQLite (one replica + volume)",
                        "Live Hindsight/SSO/hosting need customer "
                        "accounts and keys",
                        "External integrations not connected until "
                        "authorised tests succeed",
                        "Cross-company sharing disabled/not implemented"],
    }


@app.get("/api/customer-trust-report")
def customer_trust_report(authorization: str = Header(default=""),
                          request: Request = None):
    token = _token(authorization, request)
    _require_admin(token)
    return _trust_report(token)


@app.get("/api/customer-trust-report.pdf")
def customer_trust_report_pdf(authorization: str = Header(default=""),
                              request: Request = None):
    token = _token(authorization, request)
    _require_admin(token)
    report = _trust_report(token)
    lines = [report["title"], "Version: " + report["version"],
             "Generated: " + report["generated_at"], ""]
    for key in ("scope", "architecture", "memory", "security",
                "recovery", "autopilot"):
        lines.append(key.title() + ": " + report[key])
        lines.append("")
    lines.append("Limitations:")
    lines += ["- " + item for item in report["limitations"]]
    text = "\n".join(lines)
    # Minimal valid single-font PDF (no external dependency).
    escaped = []
    y = 800
    for line in text.split("\n"):
        for chunk in [line[i:i + 95] for i in range(0, max(len(line), 1), 95)]:
            safe = chunk.replace("\\", "\\\\").replace("(", "\\(") \
                        .replace(")", "\\)")
            escaped.append("BT /F1 10 Tf 40 %d Td (%s) Tj ET" % (y, safe))
            y -= 14
            if y < 40:
                break
    stream = "\n".join(escaped).encode("latin-1", "replace")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
        b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf += b"%d 0 obj\n%s\nendobj\n" % (i, obj)
    xref = len(pdf)
    pdf += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for off in offsets:
        pdf += b"%010d 00000 n \n" % off
    pdf += (b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF"
            % (len(objects) + 1, xref))
    return Response(content=bytes(pdf), media_type="application/pdf",
                    headers={"Content-Disposition":
                             "attachment; filename=ATHRIX-Customer-Trust-Report.pdf"})


@app.post("/api/demo/start", status_code=201)
def demo_start(body: DemoStartIn = None,
               authorization: str = Header(default=""),
               request: Request = None):
    token = _token(authorization, request)
    from .stores import now_iso as _now
    steps = [{"module": m, "evidence": e, "simulated": True,
              "status": "pending"} for m, e in DEMO_STEPS]
    steps[0]["status"] = "active"
    with store._connect(write=True) as conn:
        cur = conn.execute(
            "INSERT INTO demo_runs (organisation_id, mode, status,"
            " step_index, steps_json, created_at, updated_at)"
            " VALUES (?,'simulated','running',0,?,?,?)",
            (_org_id(token), json.dumps(steps), _now(), _now()))
        return {"id": cur.lastrowid, "mode": "simulated",
                "label": "START ATHRIX AUTOPILOT DEMONSTRATION "
                         "(simulated, deterministic)",
                "status": "running", "steps": steps,
                "live_mode": "Separate labelled live Hindsight demo "
                             "requires configured credentials."}


@app.get("/api/demo/{demo_id}")
def demo_get(demo_id: int, authorization: str = Header(default=""),
             request: Request = None):
    token = _token(authorization, request)
    with store._connect() as conn:
        row = conn.execute(
            "SELECT * FROM demo_runs WHERE id=? AND organisation_id=?",
            (demo_id, _org_id(token))).fetchone()
    if row is None:
        raise HTTPException(404, "demo not found")
    out = dict(row)
    out["steps"] = json.loads(out.pop("steps_json"))
    return out


@app.post("/api/demo/{demo_id}/control")
def demo_control(demo_id: int, body: DemoControlIn,
                 authorization: str = Header(default=""),
                 request: Request = None):
    token = _token(authorization, request)
    action = body.action
    from .stores import now_iso as _now
    with store._connect(write=True) as conn:
        row = conn.execute(
            "SELECT * FROM demo_runs WHERE id=? AND organisation_id=?",
            (demo_id, _org_id(token))).fetchone()
        if row is None:
            raise HTTPException(404, "demo not found")
        steps = json.loads(row["steps_json"])
        index, status = row["step_index"], row["status"]
        if action == "pause":
            status = "paused"
        elif action == "resume":
            status = "running"
        elif action in ("reset", "replay"):
            index, status = 0, "running"
            for s in steps:
                s["status"] = "pending"
            steps[0]["status"] = "active"
        elif action == "advance" and status == "running":
            if index < len(steps):
                steps[index]["status"] = "completed"
                index += 1
            if index < len(steps):
                steps[index]["status"] = "active"
            else:
                status = "completed"
        conn.execute(
            "UPDATE demo_runs SET status=?, step_index=?, steps_json=?,"
            " updated_at=? WHERE id=?",
            (status, index, json.dumps(steps), _now(), demo_id))
    return {"id": demo_id, "status": status, "step_index": index,
            "steps": steps, "simulated": True}


# ---- readiness ----

@app.get("/api/ready")
def ready(authorization: str = Header(default=""),
          request: Request = None):
    """Readiness: database + memory config + ML presence. No writes,
    no training, no remote calls."""
    checks = {}
    try:
        store.ping()
        info = _schema_info_cached()
        checks["database"] = {"ok": True,
                              "schema_version": info["schema_version"],
                              "table_count": info["table_count"]}
    except StoreError as e:
        checks["database"] = {"ok": False, "error": str(e)}
    mode, mode_error = validate_memory_config()
    checks["memory_config"] = {
        "ok": not mode_error, "mode": mode,
        "is_hindsight": mode == "hindsight" and not mode_error,
        "error": mode_error,
        "note": ("Local mock TF-IDF — NOT Hindsight."
                 if mode != "hindsight" else
                 "Hindsight configured; not probed by readiness.")}
    ml = _ml_summary(train=False)
    checks["ml"] = {"ok": True, "available": ml.get("available"),
                    "version": ml.get("version"),
                    "note": "Presence only; readiness never trains."}
    # SHIELD startup secret checks: presence/strength only, never
    # values. A weak secret / unsafe provider URL fails readiness
    # in production; locally it is reported as a warning so the
    # demo still starts honestly labelled.
    checks["shield"] = secret_checks()
    is_ready = all(checks[k].get("ok") for k in
                   ("database", "memory_config", "ml"))
    if _PRODUCTION:
        is_ready = is_ready and checks["shield"]["ok"]
    return JSONResponse(status_code=200 if is_ready else 503,
                        content={"ready": is_ready, "checks": checks,
                                 "version": VERSION})


# Static UI. FastAPI 0.168.1 (pinned) DOES provide app.frontend()
# (verified by inspecting the installed package 2026-12-16).
_dist = Path(__file__).resolve().parent.parent / "dist"
if hasattr(app, "frontend"):
    app.frontend("/", directory=str(_dist))
else:  # older FastAPI fallback, same dist/
    from fastapi.staticfiles import StaticFiles
    app.mount("/", StaticFiles(directory=str(_dist), html=True), name="static")
