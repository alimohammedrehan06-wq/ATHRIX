# SSO setup (OIDC) — PROJECT-K

PROJECT-K supports generic OpenID Connect single sign-on
(authorization code + PKCE, RS256 ID tokens). It is **disabled by
default** and password login keeps working whether or not SSO is on.

**Honest status:** implemented and tested against a fake identity
provider (`tests/test_mfa_sso.py` signs real RS256 ID tokens locally).
It has **not** been verified against a live Google or Microsoft tenant
from this repo — do that with your own tenant before relying on it.

## Environment variables (server-side only)

| Variable | Meaning |
|---|---|
| `PROJECT_K_SSO_ISSUER` | Issuer URL, e.g. `https://accounts.google.com` or `https://login.microsoftonline.com/<tenant-id>/v2.0` |
| `PROJECT_K_SSO_CLIENT_ID` | OAuth client ID from the provider |
| `PROJECT_K_SSO_CLIENT_SECRET` | Client secret — secret manager / `.env` only, never git |
| `PROJECT_K_SSO_REDIRECT_URI` | Must exactly match the provider registration, e.g. `https://your-host/api/auth/sso/callback` |
| `PROJECT_K_SSO_PROVIDER_NAME` | Button label, e.g. `Google` / `Microsoft` |
| `PROJECT_K_SSO_ALLOWED_DOMAINS` | Comma-separated email domains allowed to auto-provision, e.g. `yourcompany.com` |
| `PROJECT_K_SSO_AUTO_PROVISION` | `1` to create accounts on first SSO login (allowed domains only) |
| `PROJECT_K_SSO_ORG_ID` | Existing organisation id new SSO users join; unset = a new organisation per email domain |
| `PROJECT_K_SSO_LINK_BY_EMAIL` | `1` only if you accept linking SSO to an existing password account when the provider asserts a verified email. Default off (account-takeover guard) |

All four of issuer/client id/client secret/redirect URI must be set or
SSO stays off (the login page shows no SSO button and the endpoints
404).

## Google Workspace

1. Google Cloud Console → APIs & Services → Credentials → Create
   OAuth client ID → Web application.
2. Authorised redirect URI: `https://your-host/api/auth/sso/callback`
   (for local testing, `http://127.0.0.1:8000/api/auth/sso/callback`
   is accepted by Google for loopback).
3. Issuer: `https://accounts.google.com`. Restrict the OAuth consent
   screen to your Workspace organisation, and set
   `PROJECT_K_SSO_ALLOWED_DOMAINS=yourcompany.com`.

## Microsoft Entra ID

1. Entra admin centre → App registrations → New registration.
2. Redirect URI (Web): `https://your-host/api/auth/sso/callback`.
3. Certificates & secrets → new client secret.
4. Issuer: `https://login.microsoftonline.com/<tenant-id>/v2.0`
   (use your tenant id, not `common`, so only your organisation can
   sign in). Set `PROJECT_K_SSO_ALLOWED_DOMAINS` to your domain.

## Account rules (enforced server-side)

- A returning `(issuer, subject)` identity signs into its account.
- If the email already has a password account, SSO is **refused**
  unless `PROJECT_K_SSO_LINK_BY_EMAIL=1` and the provider asserts
  `email_verified`. This prevents takeover via an unverified email
  claim at some other provider.
- New users are created only with auto-provision on and an
  allow-listed domain; they join `PROJECT_K_SSO_ORG_ID` if set.
- SSO users have a random unknown local password — they cannot
  password-login. They can still enable MFA (TOTP) in Settings, and
  MFA is then required after SSO too.
- `state` is single-use, hashed at rest, bound to the browser via an
  HttpOnly cookie (login-CSRF guard); `nonce` and PKCE (S256) are
  verified; ID-token signature (RS256/JWKS), issuer, audience and
  expiry are all checked. Provider endpoints must be https
  (http only for localhost development).
