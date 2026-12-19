# ATHRIX SSO live-tenant guide (Google + Microsoft Entra)

> **Status: NOT live-verified.** SSO is implemented (generic OIDC,
> authorization code + PKCE S256, RS256 ID tokens verified against the
> issuer JWKS) and tested against a fake identity provider
> (`tests/test_mfa_sso.py`). It has **not** been verified against a
> live Google or Microsoft tenant. It becomes "verified" only when
> Rehan (or a teammate) completes the sign-in test at the end of this
> guide with a real tenant and records the result. Until then say
> "SSO implemented, live-tenant verification pending" — never
> "SSO works with Google/Microsoft".
>
> Background: `sso-setup.md`. Config checker:
> `scripts/verify_sso_config.py` (stdlib only, never prints secrets).

## How it works in this codebase

- Enabled only when **all four** are set: `ATHRIX_SSO_ISSUER`,
  `ATHRIX_SSO_CLIENT_ID`, `ATHRIX_SSO_CLIENT_SECRET`,
  `ATHRIX_SSO_REDIRECT_URI`. Otherwise the login page shows no SSO
  button and the SSO endpoints 404. Password login always keeps working.
- Redirect/callback path is fixed: **`/api/auth/sso/callback`**.
  Full redirect URI = `https://<your-host>/api/auth/sso/callback`
  (local test: `http://127.0.0.1:8000/api/auth/sso/callback`).
- Scope requested: `openid email profile`. `state` (single-use, hashed
  at rest, browser-bound cookie), `nonce` and PKCE are verified;
  ID-token signature/issuer/audience/expiry are checked; provider
  endpoints must be HTTPS (HTTP only for localhost).
- Account rules: returning `(issuer, subject)` signs in; an email that
  already has a password account is **refused** unless
  `ATHRIX_SSO_LINK_BY_EMAIL=1` *and* the provider asserts a verified
  email; new users only with `ATHRIX_SSO_AUTO_PROVISION=1` **and** an
  allow-listed domain in `ATHRIX_SSO_ALLOWED_DOMAINS`, joining
  `ATHRIX_SSO_ORG_ID` if set (otherwise a new organisation per email
  domain). SSO users get a random unknown local password and can still
  enable TOTP MFA, which is then required after SSO too.

## Environment variables (host secret store / local `.env` only)

| Variable | Example | Required |
|---|---|---|
| `ATHRIX_SSO_ISSUER` | `https://accounts.google.com` | yes |
| `ATHRIX_SSO_CLIENT_ID` | from provider console | yes |
| `ATHRIX_SSO_CLIENT_SECRET` | from provider console — secret | yes |
| `ATHRIX_SSO_REDIRECT_URI` | `https://your-host/api/auth/sso/callback` | yes |
| `ATHRIX_SSO_PROVIDER_NAME` | `Google` / `Microsoft` (button label) | no |
| `ATHRIX_SSO_ALLOWED_DOMAINS` | `yourcompany.com` (comma-separated) | for auto-provision |
| `ATHRIX_SSO_AUTO_PROVISION` | `1` or `0` (default off) | no |
| `ATHRIX_SSO_ORG_ID` | existing organisation id | no |
| `ATHRIX_SSO_LINK_BY_EMAIL` | `0` (keep off unless you accept the risk) | no |

## Google Workspace / Google accounts

Prerequisite: a Google Cloud project you control. For a Workspace
organisation you also want the consent screen restricted to your org.

1. [Google Cloud Console](https://console.cloud.google.com/) → select
   or create a project → **APIs & Services → OAuth consent screen**:
   choose **Internal** if you have Workspace (only your organisation
   can sign in) or **External** for personal-account testing; fill in
   app name/support email; scopes `openid`, `email`, `profile`.
2. **APIs & Services → Credentials → Create Credentials → OAuth client
   ID → Web application**. Name it e.g. `ATHRIX`.
3. **Authorised redirect URIs** — add exactly:
   `https://your-host/api/auth/sso/callback`
   For local testing also add
   `http://127.0.0.1:8000/api/auth/sso/callback` (Google accepts
   loopback HTTP). No trailing slash, no extra path — a mismatch is
   the most common failure (`redirect_uri_mismatch`).
4. Copy the **Client ID** and **Client secret** into the host secret
   store / local `.env` (never git/chat):
   `ATHRIX_SSO_ISSUER=https://accounts.google.com`,
   `ATHRIX_SSO_PROVIDER_NAME=Google`,
   `ATHRIX_SSO_ALLOWED_DOMAINS=yourcompany.com`,
   `ATHRIX_SSO_AUTO_PROVISION=1`.
5. Restart ATHRIX, run the verifier (below), then the sign-in test.

## Microsoft Entra ID (Azure AD)

Prerequisite: an Entra tenant where you can register applications
(admin consent may be required by tenant policy).

1. [Entra admin centre](https://entra.microsoft.com/) → **Identity →
   Applications → App registrations → New registration**. Name `ATHRIX`.
2. **Supported account types:** *Accounts in this organisational
   directory only* (single tenant) unless you deliberately want
   multi-tenant.
3. **Redirect URI:** platform **Web**, value exactly
   `https://your-host/api/auth/sso/callback`
   (add `http://127.0.0.1:8000/api/auth/sso/callback` too for local
   testing). Register.
4. Note the **Application (client) ID** and **Directory (tenant) ID**
   from the Overview page.
5. **Certificates & secrets → Client secrets → New client secret**;
   copy the secret **value** immediately (shown once) into the host
   secret store / `.env`.
6. **API permissions:** Microsoft Graph delegated `openid`, `profile`,
   `email` (usually present by default); grant admin consent if your
   tenant requires it. Under **Token configuration**, ensure the
   `email` claim is available if your tenant does not emit it by
   default — ATHRIX needs an email for provisioning/domain checks.
7. Set env: `ATHRIX_SSO_ISSUER=https://login.microsoftonline.com/<tenant-id>/v2.0`
   (your tenant id, **not** `common`, so other tenants cannot sign in),
   `ATHRIX_SSO_PROVIDER_NAME=Microsoft`,
   `ATHRIX_SSO_ALLOWED_DOMAINS=yourcompany.com`,
   `ATHRIX_SSO_AUTO_PROVISION=1`.
8. Restart ATHRIX, run the verifier, then the sign-in test.

## Verify configuration (before any login attempt)

```bash
# with the ATHRIX_SSO_* vars present in the environment:
python scripts/verify_sso_config.py           # offline shape checks
python scripts/verify_sso_config.py --online  # + discovery & JWKS fetch
```

Exit 0 = config complete/consistent; 1 = problems listed; 2 = SSO off
(nothing set — the default). The script never prints secret values.
`--online` proves the issuer is reachable and advertises RS256 with
RSA keys in its JWKS; it does **not** prove sign-in works.

## Live sign-in test (the actual verification)

Do this on the deployed HTTPS host (or `127.0.0.1:8000` locally) and
record date, provider, tenant type and result in your evidence notes:

1. Open the login page — the "Sign in with Google/Microsoft" button
   must be present. Absent = one of the four vars is missing.
2. Sign in with an allow-listed-domain account that has **no**
   existing ATHRIX password account → should land signed in
   (auto-provisioned into `ATHRIX_SSO_ORG_ID` or a per-domain org).
3. Sign out, sign in again with the same account → same ATHRIX account.
4. Try an account from a **non-allow-listed** domain → must be refused.
5. Try SSO with an email that already has a password account (with
   `ATHRIX_SSO_LINK_BY_EMAIL=0`) → must be refused, password login
   still works.
6. If MFA is enabled on the account, confirm TOTP is required after SSO.
7. Check the audit log records the SSO sign-ins.

Only after all of these pass on a real tenant may the team say SSO is
live-verified, and only for that provider/tenant configuration.

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| No SSO button | One of the four required vars unset/empty; restart after setting |
| `redirect_uri_mismatch` (Google) / AADSTS50011 (Microsoft) | Redirect URI differs character-for-character from the registration (scheme, host, port, trailing slash) |
| Verifier: discovery issuer mismatch | Issuer URL wrong — Google is exactly `https://accounts.google.com`; Microsoft needs `/<tenant-id>/v2.0` |
| Sign-in refused, new user | Auto-provision off, or email domain not in `ATHRIX_SSO_ALLOWED_DOMAINS` |
| Sign-in refused, existing email | Account-takeover guard working as designed; see `ATHRIX_SSO_LINK_BY_EMAIL` |
| Works locally, fails hosted | Redirect URI still points at `127.0.0.1`; register the hosted URI and update the env var |
| Secret expired (Microsoft) | Client secrets expire — create a new one, update the host secret store, restart |

## Honest feasibility before the hackathon

Google testing with a personal account + loopback redirect is
realistically under an hour. Microsoft depends on tenant permissions
(app registration/admin consent) and can stall on an admin who is not
you. Neither is required for the demo: password login + MFA already
work. Treat live SSO as a stretch goal, keep it off in the demo unless
the full sign-in test above has passed, and never demo it unverified.
