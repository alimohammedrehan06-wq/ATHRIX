# Penetration test — 2026-12-17 (internal, independent-style)

**Honest scope:** this was an internal adversarial pass run separately
from the feature work — black-box probes against a running local
instance (fresh database, mock memory) plus code review of the new
MFA/SSO code. It is **not** a certified external penetration test and
must not be presented as one. Before handling real company data, hire
an independent firm (see SECURITY.md checklist).

## Method

- 37 black-box probes: secret redaction, stored-XSS payload handling,
  cross-organisation IDOR (read/write/bootstrap), SQL-injection and
  null-byte login bypass, forged/absent tokens, CSRF on cookie auth,
  cookie flags, CSP/frame headers, static path traversal
  (`/.env`, `/../.env`, `/%2e%2e/.env`, database file), secret leakage
  via `/api/config` and `/api/service-status`, oversized body,
  malformed JSON, mass assignment, MFA bypass (password-only login,
  TOTP replay, forged challenge, disable with wrong code), login rate
  limiting, unconfigured SSO surface, CORS.
- Fake-IdP protocol tests (`tests/test_mfa_sso.py`): RS256 signature,
  `alg=none`, wrong audience/issuer, expired token, nonce mismatch,
  state reuse, PKCE verifier/challenge match, domain allow-list,
  no-silent-email-linking.
- Code review of `recallops/mfa.py`, `recallops/sso.py`, auth paths in
  `recallops/stores.py` / `recallops/main.py`.

## Findings

| # | Severity | Finding | Status |
|---|---|---|---|
| 1 | Medium | MFA challenge attempt cap was defeated: the attempt increment rolled back with the failed verification transaction, so codes could be guessed without limit (rate limit aside) | **Fixed** — attempts commit in their own transaction; regression test `test_mfa_challenge_attempt_cap` |
| 2 | Medium | MFA login lookup joined challenge+user with duplicate column names; `dict(row)` kept the challenge id as the user id, breaking recovery-code consumption (and potentially scoping checks) when ids diverged | **Fixed** — explicit column list; caught by recovery-code test |
| 3 | Low | SSO `state` was not bound to the initiating browser (login-CSRF: an attacker could complete a flow in a victim's browser) | **Fixed** — HttpOnly state cookie compared at callback |
| 4 | Low | SSO MFA challenge cookie was JavaScript-readable | **Fixed** — HttpOnly; server reads it, SPA sends only the code |
| 5 | Low | `email_verified` accepted only boolean `true`; some providers send `"true"` (functional, linking path) | **Fixed** — both accepted, linking still opt-in |
| 6 | Info | Two probe "failures" were probe artefacts: urllib merged `Set-Cookie` headers (flags verified directly: `HttpOnly; SameSite=strict`), and a too-short forged challenge returned 422 instead of 401 (still rejected) | Verified, no change |

No Critical or High findings. All other probes passed: tenant
isolation (404 cross-org), injection, CSRF, traversal, redaction,
headers, body cap, mass assignment, rate limiting, CORS absence,
MFA replay/forgery, unconfigured-SSO 404s.

## Residual risks

- In-memory per-instance rate limits; no WAF/shared limiter.
- No idle session timeout (24h absolute); bootstrap payload unbounded
  for very large organisations.
- Pattern-based secret redaction can miss novel shapes.
- MFA secret encryption key: env var or owner-only key file beside the
  database — theft of both DB and key file exposes TOTP secrets
  (passwords/sessions remain hashed). Production: secrets manager.
- SSO not yet verified against a live Google/Microsoft tenant.
- Dependency CVE status unverified (no scanner in build environment);
  transitive deps not hash-locked.
- No email verification/password reset; no breached-password check.
