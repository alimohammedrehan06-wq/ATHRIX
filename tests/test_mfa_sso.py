"""MFA (TOTP) + SSO (OIDC) tests. SSO uses a fake IdP: a locally
generated RSA key signs ID tokens and _fetch_json is substituted, so
discovery/token/JWKS never leave the process. This proves protocol
validation, NOT live Google/Microsoft compatibility (untested live)."""
import base64
import hashlib
import json
import os
import secrets
import sqlite3
import time
import urllib.parse

os.environ.setdefault("PROJECT_K_RATE_MFA_PER_5MIN", "100000")

import pytest
from fastapi.testclient import TestClient

from recallops import mfa, sso
from recallops.main import app, store

PW = "correct-horse-battery-123"
_counter = [0]


def client():
    return TestClient(app)


def signup(c=None):
    _counter[0] += 1
    c = c or client()
    email = f"mfa{_counter[0]}@example.com"
    r = c.post("/api/auth/signup", json={
        "name": "MFA User", "email": email, "password": PW,
        "org_name": "MFA Org", "seed_demo": False})
    assert r.status_code == 200, r.text
    return c, email, {"Authorization": "Bearer " + r.json()["token"]}


def totp(secret, offset=0):
    return mfa.totp_at(secret, int(time.time() // 30) + offset)


def enable_mfa(c, h):
    r = c.post("/api/auth/mfa/enroll", headers=h, json={"password": PW})
    assert r.status_code == 200, r.text
    secret = r.json()["secret"]
    r = c.post("/api/auth/mfa/confirm", headers=h,
               json={"code": totp(secret)})
    assert r.status_code == 200, r.text
    return secret, r.json()["recovery_codes"]


# ---------------- MFA ----------------

def test_mfa_enroll_requires_password_and_confirm_code():
    c, email, h = signup()
    assert c.post("/api/auth/mfa/enroll", headers=h,
                  json={"password": "wrong"}).status_code == 401
    r = c.post("/api/auth/mfa/enroll", headers=h, json={"password": PW})
    assert r.status_code == 200
    assert r.json()["otpauth_uri"].startswith("otpauth://totp/")
    # Not enabled until confirmed: password login still issues a session.
    r2 = client().post("/api/auth/login",
                       json={"email": email, "password": PW})
    assert r2.json().get("token")
    assert c.post("/api/auth/mfa/confirm", headers=h,
                  json={"code": "000000"}).status_code in (401,)
    secret = r.json()["secret"]
    ok = c.post("/api/auth/mfa/confirm", headers=h,
                json={"code": totp(secret)})
    assert ok.status_code == 200
    assert len(ok.json()["recovery_codes"]) == 10
    st = c.get("/api/auth/mfa/status", headers=h).json()
    assert st["mfa_enabled"] and st["recovery_codes_remaining"] == 10
    # Re-enrol while enabled is refused.
    assert c.post("/api/auth/mfa/enroll", headers=h,
                  json={"password": PW}).status_code == 409


def test_mfa_login_challenge_totp_and_replay_rejected():
    c, email, h = signup()
    secret, _ = enable_mfa(c, h)
    c2 = client()
    r = c2.post("/api/auth/login", json={"email": email, "password": PW})
    assert r.json()["mfa_required"] is True and "token" not in r.json()
    assert "projectk_session" not in (r.headers.get("set-cookie") or "")
    ch = r.json()["challenge_token"]
    # The code used at enrolment confirm cannot be replayed.
    assert c2.post("/api/auth/mfa/verify", json={
        "challenge_token": ch, "code": totp(secret)}).status_code == 401
    # Next-step code (within skew window) works exactly once.
    ok = c2.post("/api/auth/mfa/verify", json={
        "challenge_token": ch, "code": totp(secret, +1)})
    assert ok.status_code == 200 and ok.json()["token"]
    assert c2.post("/api/auth/mfa/verify", json={
        "challenge_token": ch, "code": totp(secret, +1)}).status_code == 401


def test_mfa_recovery_code_single_use_and_regenerate():
    c, email, h = signup()
    secret, codes = enable_mfa(c, h)
    c2 = client()
    ch = c2.post("/api/auth/login", json={
        "email": email, "password": PW}).json()["challenge_token"]
    assert c2.post("/api/auth/mfa/verify", json={
        "challenge_token": ch, "code": codes[0]}).status_code == 200
    ch = c2.post("/api/auth/login", json={
        "email": email, "password": PW}).json()["challenge_token"]
    assert c2.post("/api/auth/mfa/verify", json={
        "challenge_token": ch, "code": codes[0]}).status_code == 401
    # Regenerate requires password + a valid code; old codes die.
    r = c.post("/api/auth/mfa/recovery-codes", headers=h, json={
        "password": PW, "code": totp(secret, +1)})
    assert r.status_code == 200
    ch = c2.post("/api/auth/login", json={
        "email": email, "password": PW}).json()["challenge_token"]
    assert c2.post("/api/auth/mfa/verify", json={
        "challenge_token": ch, "code": codes[1]}).status_code == 401


def test_mfa_challenge_attempt_cap():
    c, email, h = signup()
    enable_mfa(c, h)
    c2 = client()
    ch = c2.post("/api/auth/login", json={
        "email": email, "password": PW}).json()["challenge_token"]
    for _ in range(5):
        assert c2.post("/api/auth/mfa/verify", json={
            "challenge_token": ch, "code": "000000"}).status_code == 401
    assert c2.post("/api/auth/mfa/verify", json={
        "challenge_token": ch, "code": "000000"}).status_code == 429


def test_mfa_disable_requires_password_and_code():
    c, email, h = signup()
    secret, codes = enable_mfa(c, h)
    assert c.post("/api/auth/mfa/disable", headers=h, json={
        "password": "wrong", "code": codes[0]}).status_code == 401
    assert c.post("/api/auth/mfa/disable", headers=h, json={
        "password": PW, "code": "000000"}).status_code == 401
    assert c.post("/api/auth/mfa/disable", headers=h, json={
        "password": PW, "code": codes[0]}).status_code == 200
    r = client().post("/api/auth/login",
                      json={"email": email, "password": PW})
    assert r.json().get("token")  # back to password-only


def test_mfa_secret_encrypted_and_recovery_hashed_at_rest():
    c, email, h = signup()
    secret, codes = enable_mfa(c, h)
    conn = sqlite3.connect(store.path)
    enc, = conn.execute("SELECT mfa_secret_enc FROM users WHERE email=?",
                        (email,)).fetchone()
    hashes = [r[0] for r in conn.execute(
        "SELECT code_hash FROM mfa_recovery_codes")]
    conn.close()
    assert secret not in enc and enc.startswith("v1:")
    assert all(code.replace("-", "") not in "".join(hashes)
               for code in codes)


def test_change_password_requires_mfa_when_enabled():
    c, email, h = signup()
    secret, codes = enable_mfa(c, h)
    assert c.post("/api/auth/change-password", headers=h, json={
        "current_password": PW,
        "new_password": "new-passphrase-456"}).status_code == 401
    ok = c.post("/api/auth/change-password", headers=h, json={
        "current_password": PW, "new_password": "new-passphrase-456",
        "mfa_code": codes[0]})
    assert ok.status_code == 200


# ---------------- SSO fake IdP ----------------

def _is_probable_prime(n, rounds=12):
    if n < 2:
        return False
    for p in (2, 3, 5, 7, 11, 13, 17, 19, 23, 29):
        if n % p == 0:
            return n == p
    d, r = n - 1, 0
    while d % 2 == 0:
        d //= 2
        r += 1
    for _ in range(rounds):
        a = 2 + secrets.randbelow(n - 3)
        x = pow(a, d, n)
        if x in (1, n - 1):
            continue
        for _ in range(r - 1):
            x = x * x % n
            if x == n - 1:
                break
        else:
            return False
    return True


def _gen_prime(bits=1024):
    while True:
        cand = secrets.randbits(bits) | (1 << (bits - 1)) | 1
        if _is_probable_prime(cand):
            return cand


_RSA = None


def rsa_key():
    global _RSA
    if _RSA is None:
        p = _gen_prime()
        q = _gen_prime()
        while (p * q).bit_length() != 2048:  # verifier rejects <2048
            q = _gen_prime()
        n, phi, e = p * q, (p - 1) * (q - 1), 65537
        d = pow(e, -1, phi)
        _RSA = (n, e, d)
    return _RSA


def b64url(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


ISSUER = "https://idp.example.test"


def make_id_token(claims, alg="RS256", kid="test-key"):
    n, e, d = rsa_key()
    header = {"alg": alg, "typ": "JWT", "kid": kid}
    signing = (b64url(json.dumps(header).encode()) + "."
               + b64url(json.dumps(claims).encode()))
    if alg == "none":
        return signing + "."
    k = (n.bit_length() + 7) // 8
    digest = hashlib.sha256(signing.encode()).digest()
    prefix = bytes.fromhex("3031300d060960864801650304020105000420")
    em = (b"\x00\x01" + b"\xff" * (k - len(prefix) - len(digest) - 3)
          + b"\x00" + prefix + digest)
    sig = pow(int.from_bytes(em, "big"), d, n).to_bytes(k, "big")
    return signing + "." + b64url(sig)


@pytest.fixture()
def fake_idp(monkeypatch):
    n, e, d = rsa_key()
    state = {"claims": {}, "nonce": None, "verifier_ok": None}
    monkeypatch.setenv("PROJECT_K_SSO_ISSUER", ISSUER)
    monkeypatch.setenv("PROJECT_K_SSO_CLIENT_ID", "projectk-client")
    monkeypatch.setenv("PROJECT_K_SSO_CLIENT_SECRET", "test-secret")
    monkeypatch.setenv("PROJECT_K_SSO_REDIRECT_URI",
                       "https://app.example.test/api/auth/sso/callback")
    monkeypatch.setenv("PROJECT_K_SSO_PROVIDER_NAME", "Example SSO")
    sso._cache.update(discovery=(0.0, None), jwks=(0.0, None))

    def fake_fetch(url, data=None, headers=None):
        if url.endswith("/.well-known/openid-configuration"):
            return {"issuer": ISSUER,
                    "authorization_endpoint": ISSUER + "/authorize",
                    "token_endpoint": ISSUER + "/token",
                    "jwks_uri": ISSUER + "/jwks"}
        if url.endswith("/jwks"):
            return {"keys": [{"kty": "RSA", "kid": "test-key",
                              "n": b64url(n.to_bytes(256, "big")),
                              "e": b64url(e.to_bytes(3, "big"))}]}
        if url.endswith("/token"):
            form = urllib.parse.parse_qs(data.decode())
            verifier = form["code_verifier"][0]
            state["verifier_ok"] = verifier
            claims = {"iss": ISSUER, "aud": "projectk-client",
                      "sub": "subject-1", "email": "sso.user@corp.test",
                      "email_verified": True, "name": "SSO User",
                      "exp": int(time.time()) + 600,
                      "iat": int(time.time()),
                      "nonce": state["nonce"], **state["claims"]}
            alg = state.get("alg", "RS256")
            return {"id_token": make_id_token(claims, alg=alg),
                    "access_token": "unused"}
        raise AssertionError(url)

    monkeypatch.setattr(sso, "_fetch_json", fake_fetch)
    return state


def sso_flow(c, state):
    r = c.get("/api/auth/sso/login", follow_redirects=False)
    assert r.status_code == 302, r.text
    q = urllib.parse.parse_qs(
        urllib.parse.urlparse(r.headers["location"]).query)
    assert q["code_challenge_method"] == ["S256"]
    state["nonce"] = q["nonce"][0]
    cb = c.get("/api/auth/sso/callback", params={
        "code": "auth-code", "state": q["state"][0]},
        follow_redirects=False)
    # PKCE: verifier sent to token endpoint hashes to the challenge.
    if state["verifier_ok"]:
        digest = b64url(hashlib.sha256(
            state["verifier_ok"].encode()).digest())
        assert digest == q["code_challenge"][0]
    return cb, q["state"][0]


def test_sso_disabled_by_default(monkeypatch):
    for var in ("PROJECT_K_SSO_ISSUER", "PROJECT_K_SSO_CLIENT_ID",
                "PROJECT_K_SSO_CLIENT_SECRET",
                "PROJECT_K_SSO_REDIRECT_URI"):
        monkeypatch.delenv(var, raising=False)
    c = client()
    assert c.get("/api/auth/sso/login").status_code == 404
    assert c.get("/api/config").json()["sso"]["enabled"] is False


def test_sso_auto_provision_allowed_domain(fake_idp, monkeypatch):
    monkeypatch.setenv("PROJECT_K_SSO_AUTO_PROVISION", "1")
    monkeypatch.setenv("PROJECT_K_SSO_ALLOWED_DOMAINS", "corp.test")
    c = client()
    cb, _ = sso_flow(c, fake_idp)
    assert cb.status_code == 302 and cb.headers["location"] == "/#/"
    boot = c.get("/api/bootstrap")
    assert boot.status_code == 200
    assert boot.json()["user"]["email"] == "sso.user@corp.test"
    # Second login reuses the same identity, no duplicate account.
    cb2, _ = sso_flow(client(), fake_idp)
    assert cb2.headers["location"] == "/#/"


def test_sso_rejects_unprovisioned_and_wrong_domain(fake_idp, monkeypatch):
    monkeypatch.delenv("PROJECT_K_SSO_AUTO_PROVISION", raising=False)
    fake_idp["claims"] = {"sub": "subject-unprovisioned",
                          "email": "new@corp.test"}
    cb, _ = sso_flow(client(), fake_idp)
    assert "sso_error" in cb.headers["location"]
    monkeypatch.setenv("PROJECT_K_SSO_AUTO_PROVISION", "1")
    monkeypatch.setenv("PROJECT_K_SSO_ALLOWED_DOMAINS", "other.test")
    fake_idp["claims"] = {"sub": "subject-2",
                          "email": "outsider@corp.test"}
    cb, _ = sso_flow(client(), fake_idp)
    assert "sso_error" in cb.headers["location"]


def test_sso_no_silent_email_linking(fake_idp, monkeypatch):
    c, email, h = signup()
    monkeypatch.setenv("PROJECT_K_SSO_AUTO_PROVISION", "1")
    monkeypatch.delenv("PROJECT_K_SSO_LINK_BY_EMAIL", raising=False)
    fake_idp["claims"] = {"sub": "subject-3", "email": email}
    cb, _ = sso_flow(client(), fake_idp)
    assert "sso_error" in cb.headers["location"]  # takeover guard
    monkeypatch.setenv("PROJECT_K_SSO_LINK_BY_EMAIL", "1")
    cb, _ = sso_flow(client(), fake_idp)
    assert cb.headers["location"] == "/#/"  # verified-email link opted in


@pytest.mark.parametrize("claims,alg", [
    ({"aud": "someone-else"}, "RS256"),
    ({"iss": "https://evil.example.test"}, "RS256"),
    ({"exp": 1000}, "RS256"),
    ({"nonce": "wrong-nonce"}, "RS256"),
    ({}, "none"),
])
def test_sso_rejects_bad_id_tokens(fake_idp, monkeypatch, claims, alg):
    monkeypatch.setenv("PROJECT_K_SSO_AUTO_PROVISION", "1")
    fake_idp["claims"] = {"sub": "subject-bad",
                          "email": "bad@corp.test", **claims}
    fake_idp["alg"] = alg
    # nonce override must win over the flow nonce
    cb, _ = sso_flow(client(), fake_idp)
    assert "sso_error" in cb.headers["location"]


def test_sso_state_single_use(fake_idp, monkeypatch):
    monkeypatch.setenv("PROJECT_K_SSO_AUTO_PROVISION", "1")
    c = client()
    cb, state = sso_flow(c, fake_idp)
    assert cb.headers["location"] == "/#/"
    again = c.get("/api/auth/sso/callback",
                  params={"code": "auth-code", "state": state},
                  follow_redirects=False)
    assert "sso_error" in again.headers["location"]
