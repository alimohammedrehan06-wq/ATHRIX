# Security — ATHRIX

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
- Passwords: minimum 12 characters, common-password blocklist, and
  the same policy is enforced on signup, change-password, seed/demo
  account creation and any admin-set password — no weaker path, no
  whitespace-stripping that silently changes the secret, and no
  breached-password database check is claimed (small common list
  only; see residual risks).
  Change-password endpoint verifies the current password, revokes all
  other sessions and rotates the current one. "Sign out everywhere"
  revokes every session.
- Browser session token lives **only in an `HttpOnly; SameSite=Strict`
  cookie** (`Secure` in production / `ATHRIX_COOKIE_SECURE=1`) —
  JavaScript can never read it, so XSS cannot exfiltrate it. The
  session token is **cookie-only for the browser**: it is not returned
  in JSON to browser clients and never stored in web storage.
  Mutations require a CSRF double-submit header. Non-browser API
  clients use their own credential (e.g. a scoped API key) and must
  store it like a password; a browser session cookie is not an API
  credential to copy around.
- Sessions: 256-bit random tokens, only SHA-256 hashes stored, 24-hour
  absolute expiry, max 5 live sessions per user, logout revokes
  server-side.
- Login throttling with reserved attempts (parallel guesses count):
  per email+IP, per-email-global and per-IP-global buckets. Signup and
  expensive endpoints (recall/reflect/analysis/benchmark) are
  rate-limited; signup can be closed with `ATHRIX_ALLOW_SIGNUP=0`.
- Duplicate-signup response is generic (no account enumeration message).
- **MFA (TOTP)**: optional per user unless the organisation requires
  it (below). Enrolment is **restricted**: it requires an existing
  authenticated session plus password confirmation, enrolment/
  confirmation/disable/recovery-code regeneration are rate-limited
  and audited, a half-enrolled secret cannot be used to log in, and
  enrolment cannot be started or completed from an MFA-challenge
  (pre-login) state or by another user — there is no admin enrol-on-
  behalf path. Settings enrolment with password confirmation, RFC 6238 codes with replay guard (accepted counter
  persisted), 10 single-use recovery codes stored as SHA-256 hashes,
  5-minute single-use login challenges with a 5-attempt cap, other
  sessions revoked on enrol/disable, MFA code required to change
  password / disable / regenerate codes. TOTP secrets are stored
  encrypted (encrypt-then-MAC, HMAC-SHA256), keyed from
  `ATHRIX_MFA_ENCRYPTION_KEY` or an owner-only key file beside the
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
- **SSRF / provider-URL defence**: provider base URLs are https-only
  (http only for localhost) with no credentials/query/fragment, and
  outbound targets are checked after **DNS resolution**, not just by
  hostname string — a public name resolving to a loopback/private/
  link-local/metadata address is refused, redirects to such targets
  are not followed, and user-supplied URLs are never fetched
  server-side as a feature. DNS-rebinding between check and connect
  remains a residual risk on hostile networks (see below).
- **CSV export sanitisation**: exported CSV cells are formula-
  sanitised (leading `=`, `+`, `-`, `@`, tab/CR are neutralised) so
  incident text cannot become a spreadsheet formula on open; exports
  are admin-gated, org-scoped, row-capped and audited.
- **Bootstrap/export caps**: `/api/bootstrap` and every export are
  bounded (capped collections/rows with truncation reported) and
  rate-limited — neither is an unbounded full-organisation dump, and
  hitting a cap is disclosed in the response, never silent.
- **Status disclosure**: unauthenticated status/health/readiness
  responses disclose the minimum (up/ready, coarse mode) — no secret
  values, no tenant data, no table/row detail, no version fingerprint
  beyond what the public pages already state; configured ≠ verified
  and mock mode is labelled mock, never dressed as live.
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

### Advanced build controls (API keys, webhooks, RBAC, audit, retention)

- **API keys** (webhook ingestion): high-entropy secrets generated
  server-side, shown **once** at creation/rotation, stored only as
  SHA-256 hashes with a non-secret prefix/last-4 for identification.
  Each key is organisation-scoped, carries explicit scopes (default
  least privilege: `ingest:write` can file incidents and nothing
  else — no reads, no outcome confirmation), has an optional expiry
  (expiry enforced on every call; set one), records last-used, and
  can be revoked immediately by owner/admin. Rotation issues a new
  secret and revokes the old (any overlap window, if used, is stated
  in the response and kept short). Key creation/rotation/revocation
  and every webhook delivery are audited. A leaked key is therefore
  a rate-limited incident-filing nuisance, not a data breach — but
  revoke it anyway, immediately, on any suspicion.
- **Webhook authentication**: API key required on every delivery
  (no unauthenticated ingestion, no shared-secret-in-URL), constant-
  time hash comparison, generic 401 (no oracle for unknown vs
  revoked vs expired), per-key rate limits, body-size cap and the
  same field validation/redaction as manual incidents. Deduplication
  on organisation + sender `event_id`: identical redelivery returns
  the existing incident; same `event_id` with a different payload
  is a 409, so a sender cannot silently rewrite history. Webhook
  payloads are untrusted text: stored redacted, rendered escaped,
  never executed, and a webhook can never confirm an outcome.
- **RBAC**: roles `viewer < member < admin < owner`, enforced
  server-side on every route (see `docs/API_CONTRACT.md` for the
  per-endpoint gate). **Viewers are read-only** — every mutation,
  including notes, acknowledgements and saved-view changes that
  affect shared state, is refused server-side. Members run
  incidents/runbooks/post-mortems, but **members cannot export**
  (incident/memory exports are admin+), **cannot run Self-Heal
  recovery**, and **cannot seed demo data**; admins manage API keys,
  dependencies, exports, audit viewer and outbox; only the owner
  changes organisation settings (MFA-required, retention) or purges.
  **Autopilot approval is required**: a run cannot complete steps
  until an owner/admin approves it, and a rejected run cannot
  complete steps at all. Cross-organisation access remains 404,
  never 403.
- **Audit viewer**: owner/admin, read-only, paginated/filterable.
  Audit rows are written in the same transaction as the change they
  describe and include actor, action, target, timestamp and request
  id. There is no API to edit or delete audit rows. Audit coverage
  includes: exports, API-key create/rotate/revoke, settings and
  MFA-required changes, MFA enrol/disable/recovery regeneration,
  purges, session revocations, seed runs, Self-Heal recovery,
  Autopilot create/approve/reject/step completion, role changes and
  webhook deliveries. A mutation path without an audit row is a bug,
  not a feature — report it as one.
- **Sessions**: users can list and revoke their own live sessions;
  owner/admin can revoke a member's (audited). Revocation is
  immediate and server-side. Session tokens remain hash-only at
  rest; the list endpoint never returns token material.
- **Organisation MFA-required**: owner setting; when enabled,
  members without MFA are **restricted to enrolment only** at next
  login — no app data or actions until enrolment is confirmed (the
  restricted-enrolment rules above still apply; being forced to
  enrol does not weaken password confirmation or rate limits).
  Enforcement is server-side on every route, not a UI redirect. This
  closes the earlier "MFA is opt-in only" residual risk for
  organisations that enable it — it is still off until an owner turns
  it on, so the production checklist still says enable it.
- **Retention / purge**: owner sets `retention_days`; purge is
  dry-run first with exact counts, requires explicit confirmation,
  and is audited with its counts. **Purging SQLite does not delete
  Hindsight bank memories** — provider-side deletion must be done
  and verified separately, and backups taken before a purge still
  contain the purged data until they age out. Say all three parts
  to anyone relying on deletion.
- **Secret redaction preview + scanning**: `POST
  /api/redaction/preview` is a **typed endpoint** like every other
  route — validated body schema, length bounds, `extra="forbid"`,
  authentication and rate limits; there is no untyped/raw-text
  redaction or scanning endpoint that bypasses validation. It shows
  what will be masked (kind + count, never values) and stores
  nothing; the same redaction still runs
  server-side before storage, retain and any LLM call. Treat
  preview as a UX aid, not the control. Before any public push,
  scan the repo and history for secrets (e.g. `gitleaks` or
  equivalent) — `.gitignore` prevents accidents, it does not prove
  absence. Any secret ever pasted into chat, a ticket, or a commit
  is compromised: revoke and replace it; deleting the message or
  commit is not enough.
- **Encryption at rest (guidance, honest scope)**: the app does not
  encrypt the SQLite file or backups itself. Use full-disk
  encryption (BitLocker/FileVault/LUKS) or an encrypted volume for
  the database, backups, `.env`/`settings.env`, and the MFA key
  file; keep all of them owner-only (`0600`/NTFS ACL). MFA TOTP
  secrets are additionally encrypted in the database
  (encrypt-then-MAC; key from `ATHRIX_MFA_ENCRYPTION_KEY` via a
  secrets manager in production, backed up separately from the DB —
  losing it locks out MFA users, leaking it with the DB defeats it).
  Key storage rule, no exceptions: Hindsight/Groq/API keys live only
  in server-side `.env`/`settings.env` (owner-only) or a secrets
  manager — never in the repo, `dist/`, slides, screenshots, or
  chat.
- **Backup / restore**: `scripts/backup_db.py` (online backup,
  refuses overwrite, owner-only, post-backup verification) and
  `scripts/verify_backup.py` (read-only integrity/FK/schema/counts/
  SHA-256). A backup you have never restored is a hope, not a
  backup: run the restore drill in `docs/deployment.md` and record
  it. Backups contain password/session/API-key hashes — protect
  them like the live database.

**Honest limits, restated for the advanced build: ATHRIX is NOT
unhackable and does NOT never crash.** Defence-in-depth (auth,
RBAC, tenant isolation, redaction, rate limits, audit, outbox,
readiness, verified backups) reduces likelihood and blast radius
and makes failure visible and recoverable; it does not eliminate
bugs, dependency CVEs, a compromised laptop/server, a malicious
insider with server access, or Hindsight/provider outages. The
outbox queues retains through an outage; readiness reports
un-readiness honestly; neither is high availability. One SQLite
file = one instance. Claims beyond that need the production
checklist below, done for real.

## ATHRIX SHIELD / SELF-HEAL / FUTUREGUARD (2026-12-19)

**ATHRIX SHIELD** is the visible security-posture layer (Settings,
`GET /api/shield/status`): posture checks, Security Monitor alerts,
MFA-required/coverage, active sessions and active API-key count.
Alerts are classified **suspicious (not confirmed)** vs **confirmed**
and must never be quoted as breaches while only suspicious. Secrets
stay backend-only; the panel whitelists fields and never displays a
secret, key value or session token. Response stays human-led —
alert, contain, revoke sessions/keys, preserve evidence, notify,
retain the verified outcome — and SHIELD never auto-disables a
critical service. It does not make ATHRIX unhackable: the threat
model, production checklist and residual risks in this document
still apply in full.

**ATHRIX SELF-HEAL** recovery (`POST /api/selfheal/recover`) is
allowlisted, reversible and human-approved from a labelled button;
destructive, auth-disabling, deploy or critical-restart actions are
out of scope without explicit human approval/policy, audit and
rollback. Health states (Healthy/Degraded/Recovering/Unavailable)
are measured checks, not a 100% uptime promise.

**ATHRIX FUTUREGUARD** predictions are labelled predicted — not
confirmed — with risk level, signals and evidence and no invented
percentage. Acknowledgement (`POST /api/futureguard/ack`) and
outcome recording (`POST /api/futureguard/outcome`) are
human-confirmed; only verified outcomes are retained as learning,
so a false alarm cannot silently become "history". The Dependency
Risk Map (`GET /api/dependencies/risk-map`) shows potential
downstream impact, not guaranteed failure.

## Production deployment checklist (human actions)

1. **HTTPS only**, behind a reverse proxy with TLS; set
   `ATHRIX_ENV=production` (disables `/docs` + OpenAPI, forces
   Secure cookies + HSTS). Hosted defaults are **fail-closed**:
   production behaviour is explicit opt-in, signup/SSO/LLM/cross-
   company sharing stay off or closed unless deliberately enabled,
   and a missing/invalid production setting must fail loudly rather
   than fall back to a permissive local default. Trust
   `X-Forwarded-*` headers only from your own proxy, bind the app to
   localhost/the private network so only the proxy can reach it, and
   never serve sessions/passwords over HTTP or expose the app port
   directly and call the proxy optional.
2. Secrets in the host's secret manager / server env only — never in
   git, chat, slides or the browser. Least-privilege keys; rotate on
   any suspicion. **Any key ever pasted into chat or a ticket must be
   revoked and replaced** (it is compromised by definition).
3. Close or gate signup (`ATHRIX_ALLOW_SIGNUP=0`) once accounts
   exist; open signup + Hindsight/Groq = credit-burning abuse.
4. One app instance only (single SQLite file); persistent disk;
   database + backups on **encrypted storage** (the app does not
   encrypt the SQLite file or backups itself — full-disk/volume
   encryption plus owner-only permissions is the control, and an
   unencrypted backup copy defeats it); test a restore and record
   the drill. Backups contain password/session/API-key hashes and
   the MFA key file must be backed up separately from the database,
   never in the same archive.
5. `.env` file permissions owner-only (`chmod 600 .env`; Windows:
   restrict the file's ACL to your user).
6. Hashed dependency lockfile + `pip-audit -r requirements.txt`;
   keep Python/packages patched.
7. Monitor logs (request-id correlated), set billing alerts on
   Hindsight/Groq, and rehearse incident response: revoke keys,
   revoke sessions (`/api/auth/revoke-sessions` per user), restore DB.
8. Before handling real company data: certified external penetration
   test (an internal independent-style pass is recorded in
   `evidence/penetration-test-2026-12-17.md` — it is not a
   substitute for a certified external test of the advanced
   build), enable organisation MFA-required and/or SSO with your
   tenant (verify live first), set `ATHRIX_MFA_ENCRYPTION_KEY` from
   a secrets manager, set API-key expiries and webhook rate
   limits, review the audit viewer regularly, set and rehearse
   the retention/purge policy (including Hindsight bank deletion
   and backup ageing), scan repo/history for secrets, rehearse
   the restore drill, and complete legal/privacy review.

## Residual risks (known, accepted for hackathon scope)

- MFA is opt-in per user unless the owner enables organisation
  MFA-required (advanced build); SSO is fake-IdP
  tested only until verified against a live tenant. No email
  verification or password reset, no breached-password database check
  (only a small common list).
- Rate limits are in-memory and per-instance; a distributed attacker
  or multi-instance deployment needs a shared limiter / WAF.
- Bootstrap and exports are capped and rate-limited, but caps are
  demo-scale bounds, not quotas: very large organisations still need
  real pagination/quota work, and a capped response must be read as
  truncated, not complete.
- Redaction is pattern-based; a secret in an unrecognised shape pasted
  into an incident could be stored/retained. Training + UI warnings
  mitigate; they do not eliminate.
- SQLite file theft gives password/session hashes for offline attack —
  strong passphrases, disk encryption and `0600` permissions matter.
- Session cookie has no idle timeout (24h absolute expiry only).
- SSRF defence checks resolved addresses, but DNS rebinding between
  check and connect, and a compromised provider endpoint itself,
  remain residual risks; egress firewalling is the hosted mitigation.
- SHIELD posture/alerts are only as current and complete as the
  backend checks behind `GET /api/shield/status`; absence of
  alerts is a report, not proof of safety. FUTUREGUARD quality
  depends on confirmed-outcome history and team-declared
  dependencies; SELF-HEAL cannot repair faults outside its
  allowlist or a dead host/disk.

## Reporting

Found a vulnerability? Tell the team privately (Dasari Sumith,
Mohammad Rehan Ali, G. Sree Satvik Reddy) — do not post keys, tokens or
company data in a public issue.

## Master platform security notes

SENTINEL derives alerts from the audit trail and sessions; suspicious
activity is never labelled a confirmed breach without evidence.
Deployment Guard diffs are secret-redacted and prompt-injection
stripped before analysis/storage (excerpt capped). Digital Twin/Chaos
simulations are isolated from production. Autopilot approval requires
owner/admin; rejected runs cannot complete steps. Cost Guard simulated
billing is labelled; no provider integration is claimed without
authorised credentials.
