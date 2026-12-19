"""Generic OpenID Connect single sign-on (authorization code + PKCE).

Disabled by default; enabled only when ALL of these are set:
``ATHRIX_SSO_ISSUER``, ``ATHRIX_SSO_CLIENT_ID``,
``ATHRIX_SSO_CLIENT_SECRET``, ``ATHRIX_SSO_REDIRECT_URI``.
Works with any standards-compliant provider (Google, Microsoft Entra
ID, Okta, Keycloak, ...); setup notes in docs/sso-setup.md.

Security properties, all enforced here / in the store:
- PKCE S256, random ``state`` (hashed at rest, single-use, 10-minute
  expiry) and ``nonce`` (hashed at rest, checked in the ID token).
- ID token: RS256 signature verified against the issuer JWKS
  (pure-stdlib RSA verification), ``iss``/``aud``/``exp``/``iat``/
  ``nonce`` all checked; ``alg=none`` and symmetric algs rejected.
- Issuer/token/JWKS endpoints must be https (http only for localhost
  development); responses are size-capped and timed out; the client
  secret is sent only to the token endpoint, never to the browser.
- Account rules live in the store: an existing (issuer, subject) logs
  in; an email that already has a password account is NOT silently
  linked (account-takeover guard) unless the operator explicitly sets
  ATHRIX_SSO_LINK_BY_EMAIL=1 and the IdP asserts a verified email;
  new users are provisioned only for allow-listed email domains when
  ATHRIX_SSO_AUTO_PROVISION=1.

Honest status: implemented and fake-IdP tested; NOT verified against a
live Google/Microsoft tenant from this repo (no tenant credentials).
"""
import base64
import hashlib
import hmac
import json
import os
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request

_TIMEOUT = 10
_MAX_RESPONSE = 256 * 1024
_cache = {"discovery": (0.0, None), "jwks": (0.0, None)}
_CACHE_SECONDS = 3600


class SsoError(RuntimeError):
    def __init__(self, message, status=401):
        super().__init__(message)
        self.status = status


def sso_config():
    cfg = {
        "issuer": os.getenv("ATHRIX_SSO_ISSUER", "").strip().rstrip("/"),
        "client_id": os.getenv("ATHRIX_SSO_CLIENT_ID", "").strip(),
        "client_secret": os.getenv("ATHRIX_SSO_CLIENT_SECRET", ""),
        "redirect_uri": os.getenv("ATHRIX_SSO_REDIRECT_URI", "").strip(),
        "provider_name": os.getenv("ATHRIX_SSO_PROVIDER_NAME",
                                   "your organisation").strip()
        or "your organisation",
        "allowed_domains": [d.strip().lower().lstrip("@") for d in
                            os.getenv("ATHRIX_SSO_ALLOWED_DOMAINS", "")
                            .split(",") if d.strip()],
        "auto_provision": os.getenv("ATHRIX_SSO_AUTO_PROVISION", "")
        .strip() == "1",
        "link_by_email": os.getenv("ATHRIX_SSO_LINK_BY_EMAIL", "")
        .strip() == "1",
        "org_id": os.getenv("ATHRIX_SSO_ORG_ID", "").strip(),
    }
    cfg["enabled"] = bool(cfg["issuer"] and cfg["client_id"]
                          and cfg["client_secret"] and cfg["redirect_uri"])
    return cfg


def _require_https(url, what):
    """SHIELD SSRF guard for issuer/discovery/token/JWKS endpoints
    and every redirect target: https to a public host (http only to
    loopback for a local dev IdP); private/metadata IPs, internal
    hostnames and URL credentials are refused. Query strings on a
    discovery-published endpoint are tolerated — the host is what
    the guard pins — so validation runs on scheme://netloc/path."""
    from .safety import validate_provider_url
    parts = urllib.parse.urlparse(url or "")
    candidate = urllib.parse.urlunparse(
        (parts.scheme, parts.netloc, parts.path, "", "", ""))
    if validate_provider_url(candidate) is not None:
        raise SsoError(f"SSO {what} must be an https URL to a public "
                       "host (http only for localhost); refusing to "
                       "continue.", status=503)


def _fetch_json(url, data=None, headers=None):
    """GET (or form POST) JSON with timeout + size cap. Module-level so
    tests can substitute a fake IdP."""
    _require_https(url, "endpoint")
    req = urllib.request.Request(
        url, data=data, method="POST" if data is not None else "GET",
        headers={"Accept": "application/json", **(headers or {})})

    class _GuardedRedirect(urllib.request.HTTPRedirectHandler):
        # A redirect must never bounce the client secret / code to
        # an internal or plaintext target (SSRF/redirect validation).
        def redirect_request(self, req, fp, code, msg, hdrs, newurl):
            _require_https(newurl, "redirect target")
            return super().redirect_request(req, fp, code, msg, hdrs,
                                            newurl)

    opener = urllib.request.build_opener(_GuardedRedirect)
    try:
        with opener.open(req, timeout=_TIMEOUT) as resp:
            body = resp.read(_MAX_RESPONSE + 1)
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise SsoError("The identity provider could not be reached "
                       f"({type(e).__name__}). Try again shortly.",
                       status=502) from e
    if len(body) > _MAX_RESPONSE:
        raise SsoError("Identity provider response too large.",
                       status=502)
    try:
        return json.loads(body)
    except ValueError as e:
        raise SsoError("Identity provider returned malformed JSON.",
                       status=502) from e


def discovery(cfg):
    at, doc = _cache["discovery"]
    if doc and time.time() - at < _CACHE_SECONDS:
        return doc
    _require_https(cfg["issuer"], "issuer")
    doc = _fetch_json(cfg["issuer"] + "/.well-known/openid-configuration")
    if (doc.get("issuer") or "").rstrip("/") != cfg["issuer"]:
        raise SsoError("Identity provider discovery document issuer "
                       "does not match the configured issuer.",
                       status=502)
    for field in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
        if not doc.get(field):
            raise SsoError(f"Identity provider discovery is missing "
                           f"{field}.", status=502)
        _require_https(doc[field], field)
    _cache["discovery"] = (time.time(), doc)
    return doc


def begin_login(cfg):
    """Return (authorize_url, state, nonce, code_verifier)."""
    doc = discovery(cfg)
    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    params = {
        "response_type": "code", "client_id": cfg["client_id"],
        "redirect_uri": cfg["redirect_uri"], "scope": "openid email profile",
        "state": state, "nonce": nonce,
        "code_challenge": challenge, "code_challenge_method": "S256",
    }
    url = doc["authorization_endpoint"] + "?" + urllib.parse.urlencode(params)
    return url, state, nonce, verifier


def _b64url_decode(segment):
    return base64.urlsafe_b64decode(segment + "=" * (-len(segment) % 4))


# RSASSA-PKCS1-v1_5 with SHA-256 DigestInfo prefix (RFC 8017).
_SHA256_DIGEST_INFO = bytes.fromhex(
    "3031300d060960864801650304020105000420")


def _verify_rs256(signing_input, signature, jwk):
    n = int.from_bytes(_b64url_decode(jwk["n"]), "big")
    e = int.from_bytes(_b64url_decode(jwk["e"]), "big")
    if n.bit_length() < 2048:
        return False  # refuse weak provider keys
    k = (n.bit_length() + 7) // 8
    if len(signature) != k:
        return False
    em = pow(int.from_bytes(signature, "big"), e, n).to_bytes(k, "big")
    digest = hashlib.sha256(signing_input).digest()
    expected = (b"\x00\x01" + b"\xff" * (k - len(_SHA256_DIGEST_INFO)
                                          - len(digest) - 3)
                + b"\x00" + _SHA256_DIGEST_INFO + digest)
    return hmac.compare_digest(em, expected)


def _jwks(cfg, doc):
    at, keys = _cache["jwks"]
    if keys and time.time() - at < _CACHE_SECONDS:
        return keys
    doc_jwks = _fetch_json(doc["jwks_uri"])
    keys = [k for k in doc_jwks.get("keys", [])
            if k.get("kty") == "RSA" and k.get("n") and k.get("e")]
    if not keys:
        raise SsoError("Identity provider published no usable RSA "
                       "signing keys.", status=502)
    _cache["jwks"] = (time.time(), keys)
    return keys


def validate_id_token(cfg, doc, id_token, expected_nonce_hash):
    parts = (id_token or "").split(".")
    if len(parts) != 3:
        raise SsoError("Identity provider returned a malformed ID token.")
    try:
        header = json.loads(_b64url_decode(parts[0]))
        claims = json.loads(_b64url_decode(parts[1]))
        signature = _b64url_decode(parts[2])
    except (ValueError, TypeError) as e:
        raise SsoError("Identity provider returned a malformed ID "
                       "token.") from e
    if header.get("alg") != "RS256":
        raise SsoError("ID token algorithm is not RS256; rejected.")
    keys = _jwks(cfg, doc)
    kid = header.get("kid")
    candidates = [k for k in keys if not kid or k.get("kid") == kid]
    signing_input = f"{parts[0]}.{parts[1]}".encode()
    if not any(_verify_rs256(signing_input, signature, k)
               for k in candidates):
        # Key rotation: refresh JWKS once and retry.
        _cache["jwks"] = (0.0, None)
        keys = _jwks(cfg, doc)
        candidates = [k for k in keys if not kid or k.get("kid") == kid]
        if not any(_verify_rs256(signing_input, signature, k)
                   for k in candidates):
            raise SsoError("ID token signature verification failed.")
    now = time.time()
    if (claims.get("iss") or "").rstrip("/") != cfg["issuer"]:
        raise SsoError("ID token issuer does not match.")
    aud = claims.get("aud")
    if aud != cfg["client_id"] and not (
            isinstance(aud, list) and cfg["client_id"] in aud):
        raise SsoError("ID token audience does not match this app.")
    if not isinstance(claims.get("exp"), (int, float)) \
            or claims["exp"] < now - 60:
        raise SsoError("ID token has expired.")
    if isinstance(claims.get("iat"), (int, float)) \
            and claims["iat"] > now + 300:
        raise SsoError("ID token was issued in the future.")
    nonce = claims.get("nonce") or ""
    if not hmac.compare_digest(
            hashlib.sha256(nonce.encode()).hexdigest(),
            expected_nonce_hash or ""):
        raise SsoError("ID token nonce does not match this sign-in "
                       "attempt.")
    if not claims.get("sub"):
        raise SsoError("ID token has no subject.")
    return claims


def exchange_code(cfg, code, code_verifier, expected_nonce_hash):
    doc = discovery(cfg)
    basic = base64.b64encode(
        f"{urllib.parse.quote(cfg['client_id'], safe='')}:"
        f"{urllib.parse.quote(cfg['client_secret'], safe='')}"
        .encode()).decode()
    form = urllib.parse.urlencode({
        "grant_type": "authorization_code", "code": code,
        "redirect_uri": cfg["redirect_uri"],
        "code_verifier": code_verifier}).encode()
    token = _fetch_json(doc["token_endpoint"], data=form, headers={
        "Content-Type": "application/x-www-form-urlencoded",
        "Authorization": f"Basic {basic}"})
    if not token.get("id_token"):
        raise SsoError("Identity provider did not return an ID token.")
    return validate_id_token(cfg, doc, token["id_token"],
                             expected_nonce_hash)
