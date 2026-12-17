"""Security hardening regression tests (2026-12-17).

Covers: HttpOnly cookie session + CSRF double-submit, security headers
on every response (incl. errors), body-size cap, rate limits, password
policy, change-password/revoke-sessions, redactor key shapes, provider
URL SSRF guard, DB file permissions, static traversal, CORS absence.
"""
import os
import stat
import uuid

import pytest
from fastapi.testclient import TestClient

from recallops import main
from recallops.main import app
from recallops.safety import redact, validate_provider_url
from recallops.stores import SQLiteStore

PW = "correct-horse-battery-9"


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c


def signup(c, email=None):
    email = email or f"sec-{uuid.uuid4().hex[:8]}@example.com"
    r = c.post("/api/auth/signup", json={
        "name": "Sec", "email": email, "password": PW,
        "org_name": "SecOrg", "seed_demo": False})
    assert r.status_code == 200, r.text
    return r


def csrf(c):
    return c.cookies.get("projectk_csrf")


# --- cookie session + CSRF -------------------------------------------------

def test_session_cookie_httponly_samesite_and_csrf_required(client):
    r = signup(client)
    cookies = r.headers.get_list("set-cookie")
    session = [x for x in cookies if x.startswith("projectk_session=")]
    assert session and "HttpOnly" in session[0]
    assert "SameSite=strict" in session[0].lower().replace("samesite", "SameSite") \
        or "samesite=strict" in session[0].lower()
    # Cookie alone authenticates reads...
    assert client.get("/api/bootstrap").status_code == 200
    # ...but mutations need the CSRF double-submit header.
    body = {"service": "Payments", "title": "T", "description": "D"}
    assert client.post("/api/incidents", json=body).status_code == 403
    r = client.post("/api/incidents", json=body,
                    headers={"X-CSRF-Token": csrf(client)})
    assert r.status_code == 200, r.text
    # Wrong CSRF value is rejected too.
    assert client.post("/api/incidents", json=body,
                       headers={"X-CSRF-Token": "wrong"}).status_code == 403


def test_logout_revokes_session_and_clears_cookies(client):
    signup(client)
    assert client.get("/api/bootstrap").status_code == 200
    r = client.post("/api/auth/logout",
                    headers={"X-CSRF-Token": csrf(client)})
    assert r.status_code == 200
    assert client.get("/api/bootstrap").status_code == 401


def test_change_password_rotates_and_revokes_others(client):
    r = signup(client)
    old_token = r.json()["token"]
    hdr = {"Authorization": f"Bearer {old_token}"}
    # Wrong current password rejected.
    bad = client.post("/api/auth/change-password", headers=hdr, json={
        "current_password": "nope-nope-nope", "new_password": "new-passphrase-99"})
    assert bad.status_code == 401
    ok = client.post("/api/auth/change-password", headers=hdr, json={
        "current_password": PW, "new_password": "new-passphrase-99"})
    assert ok.status_code == 200, ok.text
    # Old token revoked; new token works.
    assert client.get("/api/bootstrap", headers=hdr).status_code == 401
    new_hdr = {"Authorization": f"Bearer {ok.json()['token']}"}
    assert client.get("/api/bootstrap", headers=new_hdr).status_code == 200


def test_revoke_sessions_kills_token(client):
    r = signup(client)
    hdr = {"Authorization": f"Bearer {r.json()['token']}"}
    assert client.post("/api/auth/revoke-sessions",
                       headers=hdr).status_code == 200
    assert client.get("/api/bootstrap", headers=hdr).status_code == 401


def test_password_policy_and_signup_gate(client, monkeypatch):
    for pw in ("short", "password1234"):
        r = client.post("/api/auth/signup", json={
            "name": "S", "email": f"s-{uuid.uuid4().hex[:6]}@example.com",
            "password": pw, "org_name": "O", "seed_demo": False})
        assert r.status_code == 422, pw
    monkeypatch.setenv("PROJECT_K_ALLOW_SIGNUP", "0")
    r = client.post("/api/auth/signup", json={
        "name": "S", "email": f"s-{uuid.uuid4().hex[:6]}@example.com",
        "password": PW, "org_name": "O", "seed_demo": False})
    assert r.status_code == 403


def test_duplicate_signup_message_is_generic(client):
    email = f"dup-{uuid.uuid4().hex[:8]}@example.com"
    signup(client, email)
    r = client.post("/api/auth/signup", json={
        "name": "S", "email": email, "password": PW,
        "org_name": "O", "seed_demo": False})
    assert r.status_code == 400
    assert "already exists" not in r.text


# --- headers / CORS / traversal ---------------------------------------------

def test_security_headers_everywhere_including_errors(client):
    for path in ("/", "/api/health", "/api/bootstrap", "/nope-404"):
        r = client.get(path)
        h = r.headers
        assert "frame-ancestors 'none'" in h["content-security-policy"]
        assert "object-src 'none'" in h["content-security-policy"]
        assert h["x-frame-options"] == "DENY"
        assert h["x-content-type-options"] == "nosniff"
        assert h["referrer-policy"] == "no-referrer"
        assert "camera=()" in h["permissions-policy"]
        assert "access-control-allow-origin" not in h  # no CORS: same-origin
    assert client.get("/api/health").headers["cache-control"] == "no-store"


def test_static_traversal_and_secret_files_not_served(client):
    for path in ("/../.env", "/%2e%2e/.env", "/../project-k.db",
                 "/recallops/main.py", "/.env", "/project-k.db"):
        r = client.get(path)
        assert r.status_code in (400, 403, 404), (path, r.status_code)
        assert "HINDSIGHT_API_KEY" not in r.text


# --- body cap + rate limits --------------------------------------------------

def test_request_body_size_cap(client):
    r = signup(client)
    hdr = {"Authorization": f"Bearer {r.json()['token']}"}
    big = {"service": "S", "title": "T", "description": "x" * 300_000}
    assert client.post("/api/incidents", json=big,
                       headers=hdr).status_code == 413


def test_signup_rate_limit(client, monkeypatch):
    monkeypatch.setenv("PROJECT_K_RATE_SIGNUP_PER_HOUR", "2")
    main._RATE.clear()
    codes = []
    for _ in range(3):
        codes.append(client.post("/api/auth/signup", json={
            "name": "S", "email": f"rl-{uuid.uuid4().hex[:8]}@example.com",
            "password": PW, "org_name": "O", "seed_demo": False}).status_code)
    assert codes[:2] == [200, 200] and codes[2] == 429
    main._RATE.clear()


def test_login_throttle_counts_parallel_reservations(client, monkeypatch):
    monkeypatch.setenv("PROJECT_K_RATE_LOGIN_PER_5MIN", "3")
    main._LOGIN_FAILURES.clear()
    email = f"lt-{uuid.uuid4().hex[:8]}@example.com"
    signup(client, email)
    codes = [client.post("/api/auth/login", json={
        "email": email, "password": "wrong-password-1"}).status_code
        for _ in range(4)]
    assert codes[:3] == [401, 401, 401] and codes[3] == 429
    main._LOGIN_FAILURES.clear()


def test_ml_signals_bounded(client):
    r = signup(client)
    hdr = {"Authorization": f"Bearer {r.json()['token']}"}
    r = client.post("/api/ml/predict", headers=hdr, json={
        "text": "pool exhausted", "signals": ["x" * 501]})
    assert r.status_code == 422
    r = client.post("/api/ml/predict", headers=hdr, json={
        "text": "pool exhausted", "signals": ["a"] * 51})
    assert r.status_code == 422


# --- redactor ----------------------------------------------------------------

@pytest.mark.parametrize("raw,secret", [
    ("key gsk_abc123456789xyz end", "gsk_abc123456789xyz"),
    ("key hsk_abc123456789xyz", "hsk_abc123456789xyz"),
    ('"api_key": "supersecretvalue1"', "supersecretvalue1"),
    ("'password': 'hunter2secret'", "hunter2secret"),
    ("session_token=abc123secret", "abc123secret"),
    ("aws_secret_access_key = wJalrXUtnFEMIK7MDENG", "wJalrXUtnFEMIK7MDENG"),
    ("postgres://user:s3cr3tpass@db.internal:5432/app", "s3cr3tpass"),
    ("Bearer abcdefgh12345678", "abcdefgh12345678"),
    ("eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.sigpart123",
     "eyJhbGciOiJIUzI1NiJ9"),
    ("ghp_1234567890abcdefghij1234", "ghp_1234567890abcdefghij1234"),
    ("AKIAIOSFODNN7EXAMPLE", "AKIAIOSFODNN7EXAMPLE"),
    ("-----BEGIN RSA PRIVATE KEY-----\nMIIsecret\n-----END RSA PRIVATE KEY-----",
     "MIIsecret"),
    ("cookie: session=abc123secret; x=1", "abc123secret"),
    ("mail me at jane.doe@company.example", "jane.doe@company.example"),
])
def test_redactor_covers_real_secret_shapes(raw, secret):
    assert secret not in redact(raw)


def test_redactor_keeps_normal_incident_text():
    text = "Checkout 502 at 2026-12-16T10:30:00Z, pool exhausted, 429s"
    assert redact(text) == text


def test_secret_in_incident_is_stored_redacted(client):
    r = signup(client)
    hdr = {"Authorization": f"Bearer {r.json()['token']}"}
    created = client.post("/api/incidents", headers=hdr, json={
        "service": "Payments", "title": "leak gsk_abc123456789xyz",
        "description": "api_key=supersecretvalue1 in logs",
        "logs": ["Authorization: Bearer abcdefgh12345678"]}).json()
    blob = str(created)
    for secret in ("gsk_abc123456789xyz", "supersecretvalue1",
                   "abcdefgh12345678"):
        assert secret not in blob


# --- provider URL guard -------------------------------------------------------

@pytest.mark.parametrize("url", [
    "https://api.hindsight.ai", "https://api.groq.com/openai/v1",
    "http://localhost:8888", "http://127.0.0.1:8888"])
def test_provider_url_allows_safe(url):
    assert validate_provider_url(url) is None


@pytest.mark.parametrize("url", [
    "http://api.example.com", "http://169.254.169.254/latest",
    "https://user:pass@api.example.com", "ftp://api.example.com",
    "https://api.example.com/?x=1", "not-a-url", ""])
def test_provider_url_rejects_unsafe(url):
    assert validate_provider_url(url)


def test_hindsight_config_rejects_plaintext_remote(monkeypatch):
    from recallops.memory import validate_memory_config
    monkeypatch.setenv("MEMORY_MODE", "hindsight")
    monkeypatch.setenv("HINDSIGHT_BASE_URL", "http://evil.example.com")
    mode, error = validate_memory_config()
    assert error and "https" in error


# --- DB permissions ------------------------------------------------------------

@pytest.mark.skipif(os.name != "posix", reason="POSIX permissions")
def test_database_file_is_owner_only(tmp_path):
    store = SQLiteStore(tmp_path / "perm.db")
    mode = stat.S_IMODE(os.stat(store.path).st_mode)
    assert mode == 0o600
    backup = store.backup_to(tmp_path / "backup.db")
    assert stat.S_IMODE(os.stat(backup["backup_path"]).st_mode) == 0o600
