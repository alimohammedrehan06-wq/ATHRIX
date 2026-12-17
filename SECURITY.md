# Security — PROJECT-K

**Honest headline: no system is unhackable.** This document describes
the defence-in-depth that is implemented and tested, the residual risks,
and what a human must still do before any public launch. Claims here are
backed by `tests/test_security_hardening.py` unless marked as guidance.

## Threat model

Assets: company incident data (per-organisation), user credentials and
sessions, server-side API keys (Hindsight, optional Groq).
Attackers: unauthenticated internet users (if hosted), malicious or
curious users of another organisation, XSS/CSRF via a victim's browser,
credential stuffers, and anyone who obtains the database file or repo.
Out of scope for this build: a compromised laptop/server OS, a malicious
insider with server access, supply-chain compromise of pinned packages.

## Implemented controls

### Authentication & sessions
- PBKDF2-HMAC-SHA256, 600k iterations, per-user salt, constant-time
  compare, dummy hash for unknown emails (no login enumeration/timing
  oracle), rehash-on-login when iterations rise.
- Passwords: minimum 12 characters, common-password blocklist.
  Change-password endpoint verifies the current password, revokes all
  other sessions and rotates the current one. "Sign out everywhere"
  revokes every session.
- Browser session token lives **only in an `HttpOnly; SameSite=Strict`
  cookie** (`Secure` in production / `PROJECT_K_COOKIE_SECURE=1`) —
  JavaScript can never read it, so XSS cannot exfiltrate it. Mutations
  require a CSRF double-submit header. Non-browser API clients may use
  `Authorization: Bearer` and must store that token like a password.
- Sessions: 256-bit random tokens, only SHA-256 hashes stored, 24-hour
  absolute expiry, max 5 live sessions per user, logout revokes
  server-side.
- Login throttling with reserved attempts (parallel guesses count):
  per email+IP, per-email-global and per-IP-global buckets. Signup and
  expensive endpoints (recall/reflect/analysis/benchmark) are
  rate-limited; signup can be closed with `PROJECT_K_ALLOW_SIGNUP=0`.
- Duplicate-signup response is generic (no account enumeration message).
- **MFA (TOTP)**: optional per user, Settings enrolment with password
  confirmation, RFC 6238 codes with replay guard (accepted counter
  persisted), 10 single-use recovery codes stored as SHA-256 hashes,
  5-minute single-use login challenges with a 5-attempt cap, other
  sessions revoked on enrol/disable, MFA code required to change
  password / disable / regenerate codes. TOTP secrets are stored
  encrypted (encrypt-then-MAC, HMAC-SHA256), keyed from
  `PROJECT_K_MFA_ENCRYPTION_KEY` or an owner-only key file beside the
  database — set the env key from a secrets manager in production and
  back it up separately from the DB.
- **SSO (OIDC)**: optional, off by default, generic authorization-code
  + PKCE (S256) with state (single-use, hashed, browser-bound cookie)
  and nonce, RS256 ID-token verification against provider JWKS,
  iss/aud/exp checks, https-only provider endpoints, domain allow-list
  auto-provisioning, and no silent email linking (takeover guard).
  Setup: `docs/sso-setup.md`. Fake-IdP tested; **not yet verified
  against a live Google/Microsoft tenant**.
- Internal independent-style penetration test 2026-12-17:
  `evidence/penetration-test-2026-12-17.md` (not a certified external
  test).

### Authorisation / tenant isolation
- Organisation id always derives from the session, never client input.
  Every record lookup is scoped `id AND organisation_id`; another
  organisation's record is 404, not 403. Hindsight uses per-organisation
  banks and refuses a shared bank. No cross-tenant path found in audit.

### Injection / XSS / CSRF / CORS
- SQL: every value is a bound parameter; the only interpolated SQL uses
  internal allowlisted identifiers.
- XSS: systematic escaping before `innerHTML`, `textContent` for toasts/
  dialogs, no inline event handlers or inline styles, strict CSP
  (`default-src 'self'; script-src 'self'; style-src 'self';
  object-src 'none'; base-uri 'none'; form-action 'self';
  frame-ancestors 'none'`), `X-Frame-Options: DENY`, `nosniff`,
  `Referrer-Policy: no-referrer`, `Permissions-Policy`,
  COOP/CORP same-origin, `Cache-Control: no-store` on `/api/*`, HSTS
  when served over HTTPS / in production. Headers are set by an outer
  ASGI middleware so even 500 responses carry them.
- CSRF: SameSite=Strict cookies + double-submit token on mutations;
  Bearer auth is not ambient. CORS: no CORS middleware at all —
  same-origin only, no wildcard.
- Request body capped at 256 KB before parsing (413). All fields
  length-bounded, `extra="forbid"` (no mass assignment), enums are
  `Literal`s, ML `signals` bounded, pagination offsets capped.
- Static serving is a fixed `dist/` directory; `../`, `.env` and
  database paths are not served (tested).

### Secrets & sensitive data
- API keys are server-side environment only; never in `dist/`, git,
  zip, logs, errors or API responses (status endpoints report
  configured/not, never values). `.gitignore` covers `.env*`, databases,
  backups, `*.pem/*.key/*.p12`, credentials files, logs.
- Provider base URLs are validated: **https required** (http only for
  localhost), no credentials/query/fragment — a tampered env var cannot
  send a key in clear or to a metadata address. The Groq client does
  not follow redirects (which would forward the `Authorization` header).
- Redaction before storage, Hindsight retain and any LLM call, and on
  reflect/error output: provider key shapes (`gsk_`, `hsk_`, `sk-`,
  GitHub, AWS, Slack, Google), JWTs, PEM private keys, URL credentials,
  `key=value` / JSON-quoted secrets, bearer/basic/cookie headers,
  emails, card-like numbers. Pattern redaction can still miss novel
  shapes — the UI warns never to paste secrets.
- Logs carry method/path/status/latency/request-id only. Validation
  errors never echo submitted input. 500s are generic. Upstream error
  text is redacted and truncated.
- Database file and backups are created owner-only (`0600` on POSIX;
  on Windows use NTFS ACLs — see checklist). Backups use the SQLite
  online-backup API, refuse to overwrite the live DB, and are
  integrity-checked. **Backups are not encrypted by the app** — store
  them on encrypted media (BitLocker/FileVault/LUKS) or encrypt the
  file before moving it.

### Dependencies
Direct dependencies are exact-pinned. Transitive dependencies are not
hash-locked yet, and `run.sh`/`run.bat` pip-install on launch — before
a public launch, generate a hashed lockfile and run `pip-audit`
(checklist below). No known-vulnerability scan was available in the
build environment, so CVE status is unverified, not clean.

## Production deployment checklist (human actions)

1. **HTTPS only**, behind a reverse proxy with TLS; set
   `PROJECT_K_ENV=production` (disables `/docs` + OpenAPI, forces
   Secure cookies + HSTS). Never serve sessions/passwords over HTTP.
2. Secrets in the host's secret manager / server env only — never in
   git, chat, slides or the browser. Least-privilege keys; rotate on
   any suspicion. **Any key ever pasted into chat or a ticket must be
   revoked and replaced** (it is compromised by definition).
3. Close or gate signup (`PROJECT_K_ALLOW_SIGNUP=0`) once accounts
   exist; open signup + Hindsight/Groq = credit-burning abuse.
4. One app instance only (single SQLite file); persistent disk;
   database + backups on encrypted storage, owner-only permissions;
   test a restore.
5. `.env` file permissions owner-only (`chmod 600 .env`; Windows:
   restrict the file's ACL to your user).
6. Hashed dependency lockfile + `pip-audit -r requirements.txt`;
   keep Python/packages patched.
7. Monitor logs (request-id correlated), set billing alerts on
   Hindsight/Groq, and rehearse incident response: revoke keys,
   revoke sessions (`/api/auth/revoke-sessions` per user), restore DB.
8. Before handling real company data: certified external penetration
   test (an internal independent-style pass is recorded in
   `evidence/penetration-test-2026-12-17.md`), enable MFA for all
   users and/or SSO with your tenant (verify live first), set
   `PROJECT_K_MFA_ENCRYPTION_KEY` from a secrets manager, audit-log
   review UI, data-retention/deletion policy, and legal/privacy
   review.

## Residual risks (known, accepted for hackathon scope)

- MFA is opt-in per user (not enforced org-wide); SSO is fake-IdP
  tested only until verified against a live tenant. No email
  verification or password reset, no breached-password database check
  (only a small common list).
- Rate limits are in-memory and per-instance; a distributed attacker
  or multi-instance deployment needs a shared limiter / WAF.
- Bootstrap returns the organisation's full record set (bounded by
  rate limits, not quotas); very large orgs need pagination/quota work.
- Redaction is pattern-based; a secret in an unrecognised shape pasted
  into an incident could be stored/retained. Training + UI warnings
  mitigate; they do not eliminate.
- SQLite file theft gives password/session hashes for offline attack —
  strong passphrases, disk encryption and `0600` permissions matter.
- Session cookie has no idle timeout (24h absolute expiry only).

## Reporting

Found a vulnerability? Tell the team privately (Dasari Sumith,
Mohammad Rehan Ali, G. Sree Satvik Reddy) — do not post keys, tokens or
company data in a public issue.
