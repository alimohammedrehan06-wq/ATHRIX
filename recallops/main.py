"""PROJECT-K (codename RecallOps) — local FastAPI app + SQLite + Hindsight.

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
import hmac
import json
import logging
import os
import re
import secrets
import threading
import time
import uuid
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Literal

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
from .seed_data import (BENCHMARK_CASES, DEPLOY_EXAMPLES, SCENARIOS,
                        SEED_MEMORIES, SERVICES)  # noqa: E402
from .stores import SQLiteStore, StoreError, now_iso, payload_hash  # noqa: E402

VERSION = "1.3.0-project-k-formal"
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

# The only structured store: persistent local SQLite (PROJECT_K_DB_PATH,
# default project-k.db in the repo root). Real data, no account needed.
store = SQLiteStore()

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

_PRODUCTION = os.getenv("PROJECT_K_ENV", "").strip().lower() == "production"
app = FastAPI(title="PROJECT-K — AI-Powered Self-Learning Incident "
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
            or os.getenv("PROJECT_K_COOKIE_SECURE", "").strip() == "1")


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


def _check_rate(request, bucket, limit, window=60):
    ip = (request.client.host if request is not None and request.client
          else "?")
    if not _rate_limit(f"{bucket}:{ip}", limit, window):
        raise HTTPException(429, "Too many requests. Wait a little "
                                 "and try again.")


@app.middleware("http")
async def correlation_and_logging(request: Request, call_next):
    rid = _request_id(request)
    started = time.perf_counter()
    status = 500
    try:
        if request.url.path.startswith("/api/"):
            _check_rate(request, "api",
                        _limit_env("PROJECT_K_RATE_API_PER_MIN", 600))
        response = await call_next(request)
        status = response.status_code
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
        if v.lower() in _COMMON_PASSWORDS:
            raise ValueError("password is too common; choose a longer, "
                             "unique passphrase (12+ characters)")
        return v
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


def _set_session_cookies(response, token):
    """Browser sessions live in an HttpOnly cookie (JS can never read
    the token, so XSS cannot exfiltrate it) + a readable CSRF cookie
    for double-submit checks. SameSite=Strict; Secure in production /
    PROJECT_K_COOKIE_SECURE=1 (local http://127.0.0.1 demo still works).
    The token is also returned in JSON for non-browser API clients,
    which must store it like a password; the web UI ignores it."""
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
             and database.get("table_count") == 16)
    return {
        "ok": bool(db_ok and not mode_error),
        "product": "PROJECT-K", "codename": "RecallOps",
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
    return {"ok": not mode_error, "product": "PROJECT-K",
            "version": VERSION, "data_mode": store.mode,
            "memory_mode": mode, "memory_config_error": mode_error,
            "note": "Liveness only; /api/service-status has detail."}


@app.get("/api/service-status")
def service_status():
    """Settings page: same honest status as /api/health."""
    return _service_status()


@app.get("/api/config")
def config():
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
    return {"product": "PROJECT-K", "codename": "RecallOps",
            "title": "AI-Powered Self-Learning Incident Intelligence Agent",
            "team": TEAM, "version": VERSION, "data_mode": store.mode,
            "memory_mode": _memory_mode(),
            "is_hindsight": _memory_mode() == "hindsight" and not _mode_error,
            "service_status": _service_status(), "llm": llm_status(),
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
    if os.getenv("PROJECT_K_ALLOW_SIGNUP", "1").strip() == "0":
        raise HTTPException(403, "Sign-up is closed on this deployment. "
                                 "Ask your administrator for an account.")
    _check_rate(request, "signup",
                _limit_env("PROJECT_K_RATE_SIGNUP_PER_HOUR", 20), 3600)
    result = store.signup(redact(body.name), body.email, body.password,
                          redact(body.org_name))
    if body.seed_demo:
        try:
            result["seed"] = store.bulk_seed(result["token"], SEED_MEMORIES)
            result["seed_note"] = ("78 simulated stories seeded into local SQLite. "
                                   "Hindsight retain is separate (scripts/seed.py) "
                                   "and is never done live.")
        except StoreError as e:  # account exists; say so honestly
            result["seed"] = None
            result["seed_note"] = f"Account created but demo seed failed: {e}"
    _set_session_cookies(response, result["token"])
    return result


_LOGIN_FAILURES = {}
_LOGIN_LOCK = threading.Lock()


@app.post("/api/auth/login")
def login(body: Login, request: Request, response: Response):
    """Throttled with reserved attempts (parallel guesses count too):
    per email+IP, per-email-global and per-IP-global buckets."""
    email = body.email.strip().lower()
    ip = (request.client.host if request is not None and request.client
          else "?")
    buckets = [(f"login:{email}:{ip}",
                _limit_env("PROJECT_K_RATE_LOGIN_PER_5MIN", 10)),
               (f"login-email:{email}",
                _limit_env("PROJECT_K_RATE_LOGIN_EMAIL_PER_5MIN", 20)),
               (f"login-ip:{ip}",
                _limit_env("PROJECT_K_RATE_LOGIN_IP_PER_5MIN", 50))]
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
        result = store.login(body.email, body.password)
    except StoreError:
        raise  # reserved attempts stay counted
    with _LOGIN_LOCK:
        for key, _ in buckets:
            _LOGIN_FAILURES.pop(key, None)
    if result.get("token"):  # absent when MFA challenge is required
        _set_session_cookies(response, result["token"])
    return result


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
        if v.lower() in _COMMON_PASSWORDS:
            raise ValueError("password is too common; choose a longer, "
                             "unique passphrase (12+ characters)")
        return v


@app.post("/api/auth/change-password")
def change_password(body: ChangePassword, response: Response,
                    authorization: str = Header(default=""),
                    request: Request = None):
    _check_rate(request, "change-password", 10, 3600)
    result = store.change_password(_token(authorization, request),
                                   body.current_password,
                                   body.new_password,
                                   mfa_code=body.mfa_code)
    _set_session_cookies(response, result["token"])  # rotated session
    return result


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
                _limit_env("PROJECT_K_RATE_MFA_PER_5MIN", 20), 300)
    challenge = body.challenge_token or request.cookies.get(
        "projectk_mfa_challenge", "")
    if not challenge:
        raise HTTPException(401, "This sign-in attempt has expired. "
                                 "Sign in again.")
    result = store.mfa_verify_login(challenge, body.code)
    _set_session_cookies(response, result["token"])
    response.delete_cookie("projectk_mfa_challenge", path="/",
                           samesite="strict", secure=_secure_cookies())
    return result


@app.get("/api/auth/mfa/status")
def mfa_status(authorization: str = Header(default=""),
               request: Request = None):
    return store.mfa_status(_token(authorization, request))


@app.post("/api/auth/mfa/enroll")
def mfa_enroll(body: MfaPassword, request: Request,
               authorization: str = Header(default="")):
    _check_rate(request, "mfa-enroll",
                _limit_env("PROJECT_K_RATE_MFA_PER_5MIN", 20), 300)
    return store.mfa_enroll(_token(authorization, request), body.password)


@app.post("/api/auth/mfa/confirm")
def mfa_confirm(body: MfaCode, request: Request,
                authorization: str = Header(default="")):
    _check_rate(request, "mfa-confirm",
                _limit_env("PROJECT_K_RATE_MFA_PER_5MIN", 20), 300)
    return store.mfa_confirm(_token(authorization, request), body.code)


@app.post("/api/auth/mfa/disable")
def mfa_disable(body: MfaPasswordCode, request: Request,
                authorization: str = Header(default="")):
    _check_rate(request, "mfa-disable",
                _limit_env("PROJECT_K_RATE_MFA_PER_5MIN", 20), 300)
    return store.mfa_disable(_token(authorization, request),
                             body.password, body.code)


@app.post("/api/auth/mfa/recovery-codes")
def mfa_recovery_codes(body: MfaPasswordCode, request: Request,
                       authorization: str = Header(default="")):
    _check_rate(request, "mfa-recovery",
                _limit_env("PROJECT_K_RATE_MFA_PER_5MIN", 20), 300)
    return store.mfa_regenerate_recovery(
        _token(authorization, request), body.password, body.code)


@app.get("/api/auth/sso/login")
def sso_login(request: Request):
    cfg = _sso.sso_config()
    if not cfg["enabled"]:
        raise HTTPException(404, "SSO is not configured on this "
                                 "deployment.")
    _check_rate(request, "sso-login",
                _limit_env("PROJECT_K_RATE_SSO_PER_5MIN", 30), 300)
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
                _limit_env("PROJECT_K_RATE_SSO_PER_5MIN", 30), 300)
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


def _diagnose(incident, memories, org_id):
    # Never recall this incident's own retained outcome back at itself.
    pool = [m for m in memories
            if str(m.get("source_incident_id")) != str(incident.get("id"))]
    provider = get_provider(pool, org_id)
    args = (incident["service"], incident["symptoms"],
            incident.get("recent_change", ""), incident.get("logs") or [])
    try:
        diagnosis = diagnose_with_memory(*args, provider=provider)
        _log_activity(org_id, "recall", provider,
                      result_count=len(diagnosis.get("evidence", [])),
                      incident_id=incident.get("id"),
                      query=f"{incident['service']}: {incident['title']}")
    finally:
        _close_provider(provider)
    return diagnosis, {"memory_off": diagnose_without_memory(*args),
                       "ml_pattern_model": _ml_summary(),
            "design": "formal-classic",
            "sso": {"enabled": _sso.sso_config()["enabled"],
                    "provider_name": _sso.sso_config()["provider_name"]},
            "baseline_label": "Memory-off is a generic runbook "
                                         "baseline, not the same LLM without memory."}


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
    data = store.create_incident(token, incident, timeline)
    inc = data["incident"]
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
                "compare": {"ml_pattern_model": _ml_summary(train=True)}}
    analysis = _analysis(inc, diagnosis)
    analysis["ml_pattern"] = _ml_for_incident(token, inc)
    return {"incident": inc, "duplicate": bool(data.get("duplicate")),
            "timeline_event": data.get("timeline_event"),
            "diagnosis": diagnosis, "analysis": analysis,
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
    _check_rate(request, "analysis", _limit_env("PROJECT_K_RATE_MEMORY_PER_MIN", 60))
    data = _bootstrap(_token(authorization, request))
    inc = _find_incident(data, incident_id)
    org_id = (data.get("organisation") or {}).get("id")
    diagnosis, compare = _diagnose(inc, data["memories"], org_id)
    analysis = _analysis(inc, diagnosis)
    analysis["ml_pattern"] = _ml_for_incident(_token(authorization, request), inc)
    return {**_incident_bundle(data, inc), "diagnosis": diagnosis,
            "analysis": analysis, "compare": compare}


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
    data = store.record_outcome(_token(authorization, request), incident_id, {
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
    try:
        try:
            retain = provider.retain(memory)
        except MemoryUnavailable as e:
            raise MemoryUnavailable(
                f"Outcome {memory.get('id')} was saved in the data store, but "
                "Hindsight retain "
                f"failed: {e} Re-run scripts/seed.py --hindsight once healthy "
                "(document_id makes it an upsert).",
                retryable=e.retryable, operation="retain") from e
        _log_activity(data.get("organisation_id"), "retain", provider,
                      result_count=1, incident_id=incident_id)
    finally:
        _close_provider(provider)
    # A duplicate retry re-runs retain deliberately: the stable
    # document_id makes it an upsert (and recovers a retain that failed
    # after the first data write), never a second memory.
    return {**data, "duplicate": bool(data.get("duplicate")),
            "retain": retain, "retained": True,
            "guardrail": {"dangerous": bool(dangers), "dangers": dangers,
                          "human_approved": body.human_approved}}


@app.post("/api/memory/recall")
def memory_recall(body: Recall, authorization: str = Header(default=""), request: Request = None):
    """Memory Centre recall: one bootstrap read + provider recall. Ranked
    candidates with actual score components — not all are relevant, and
    no relevance narrative is invented."""
    _check_rate(request, "recall", _limit_env("PROJECT_K_RATE_MEMORY_PER_MIN", 60))
    data = _bootstrap(_token(authorization, request))
    org_id = (data.get("organisation") or {}).get("id")
    provider = get_provider(data["memories"], org_id)
    try:
        query = redact(body.query)
        hits = provider.recall(query, service=body.service, limit=body.limit)
        _log_activity(org_id, "recall", provider, result_count=len(hits),
                      query=query)
        return _memory_recall_payload(body, query, provider, data, hits)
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
    _check_rate(request, "reflect", _limit_env("PROJECT_K_RATE_MEMORY_PER_MIN", 60))
    data = _bootstrap(_token(authorization, request))
    org_id = (data.get("organisation") or {}).get("id")
    memories = data["memories"]
    provider = get_provider(memories, org_id)
    try:
        query = redact(body.query)
        hits = provider.recall(query, limit=12) if memories else []
        reflection = provider.reflect(query, hits, mode="patterns")
        _log_activity(org_id, "reflect", provider,
                      result_count=len(reflection.get("based_on", [])),
                      query=query)
        return {
            "query": query, "provider": provider.name,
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
    finally:
        _close_provider(provider)


@app.post("/api/deploys/risk-check")
def deploy_risk(body: DeployRisk, authorization: str = Header(default=""), request: Request = None):
    _check_rate(request, "deploy-risk", _limit_env("PROJECT_K_RATE_MEMORY_PER_MIN", 60))
    data = _bootstrap(_token(authorization, request))
    org_id = (data.get("organisation") or {}).get("id")
    provider = get_provider(data["memories"], org_id)
    try:
        result = deploy_risk_check(redact(body.service), redact(body.change),
                                   provider=provider)
        _log_activity(org_id, "recall", provider,
                      result_count=len(result.get("evidence", [])),
                      query=f"deploy risk: {redact(body.service)}")
        return result
    finally:
        _close_provider(provider)


@app.get("/api/benchmark")
def benchmark(authorization: str = Header(default=""), request: Request = None):
    """26 cases, one bootstrap read. (Hindsight mode still makes recall
    calls to Hindsight per case.)"""
    _check_rate(request, "benchmark", _limit_env("PROJECT_K_RATE_BENCHMARK_PER_MIN", 6))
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
                   authorization: str = Header(default=""), request: Request = None):
    """Paginated incident list, newest first (bootstrap remains the
    consolidated read)."""
    return store.list_incidents_page(_token(authorization, request), limit, offset,
                                     status)


@app.get("/api/memories")
def memories_page(limit: int = Query(default=50, ge=1, le=200),
                  offset: int = Query(default=0, ge=0, le=100000),
                  authorization: str = Header(default=""), request: Request = None):
    """Paginated memories, oldest first."""
    return store.list_memories_page(_token(authorization, request), limit, offset)


@app.post("/api/seed-demo")
def seed_demo(authorization: str = Header(default=""), request: Request = None):
    """Idempotent bulk seed into local SQLite: simulated stories."""
    return store.bulk_seed(_token(authorization, request), SEED_MEMORIES)


# Static UI. FastAPI 0.168.1 (pinned) DOES provide app.frontend()
# (verified by inspecting the installed package 2026-12-16).
_dist = Path(__file__).resolve().parent.parent / "dist"
if hasattr(app, "frontend"):
    app.frontend("/", directory=str(_dist))
else:  # older FastAPI fallback, same dist/
    from fastapi.staticfiles import StaticFiles
    app.mount("/", StaticFiles(directory=str(_dist), html=True), name="static")
