#!/usr/bin/env python3
"""Verify ATHRIX SSO (OIDC) configuration without printing secrets.

Stdlib only. Usage:
    python scripts/verify_sso_config.py            # env checks only
    python scripts/verify_sso_config.py --online   # + discovery/JWKS

Exit codes: 0 = configuration looks consistent, 1 = problems found,
2 = SSO not configured (all four required vars missing = SSO off,
which is the default and not an error in the app itself).

This checks configuration shape and, with --online, that the issuer
discovery document and JWKS are reachable and self-consistent. It
does NOT perform a login and does NOT prove live-tenant sign-in works:
only a real sign-in through the browser against your Google/Microsoft
tenant proves that (see docs/sso-live-tenant-guide.md).
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

REQUIRED = ("ATHRIX_SSO_ISSUER", "ATHRIX_SSO_CLIENT_ID",
            "ATHRIX_SSO_CLIENT_SECRET", "ATHRIX_SSO_REDIRECT_URI")
OPTIONAL = ("ATHRIX_SSO_PROVIDER_NAME", "ATHRIX_SSO_ALLOWED_DOMAINS",
            "ATHRIX_SSO_AUTO_PROVISION", "ATHRIX_SSO_ORG_ID",
            "ATHRIX_SSO_LINK_BY_EMAIL")
TIMEOUT = 10
MAX_BYTES = 256 * 1024


def is_https_or_loopback(url):
    p = urllib.parse.urlparse(url or "")
    if p.scheme == "https" and p.netloc:
        return True
    return p.scheme == "http" and p.hostname in (
        "localhost", "127.0.0.1", "::1")


def fetch_json(url):
    req = urllib.request.Request(
        url, headers={"Accept": "application/json",
                      "User-Agent": "athrix-verify-sso/1.0"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        body = resp.read(MAX_BYTES + 1)
    if len(body) > MAX_BYTES:
        raise ValueError("response too large")
    return json.loads(body)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--online", action="store_true",
                    help="also fetch issuer discovery + JWKS")
    args = ap.parse_args(argv)

    env = {k: os.getenv(k, "").strip() for k in REQUIRED + OPTIONAL}
    problems, warnings = [], []

    present = [k for k in REQUIRED if env[k]]
    for k in REQUIRED:
        # Never print values: client secret must not leak, and the
        # others are reported by name only for consistency.
        print(f"{'SET    ' if env[k] else 'MISSING'}  {k}")
    for k in OPTIONAL:
        print(f"{'set    ' if env[k] else 'unset  '}  {k} (optional)")

    if not present:
        print("\nSSO is OFF (none of the four required vars set). "
              "This is the default; password login still works.")
        return 2
    if len(present) < len(REQUIRED):
        missing = [k for k in REQUIRED if not env[k]]
        print("\nFAIL: partial SSO config — the app keeps SSO off "
              "until all four are set. Missing: " + ", ".join(missing))
        return 1

    issuer = env["ATHRIX_SSO_ISSUER"].rstrip("/")
    redirect = env["ATHRIX_SSO_REDIRECT_URI"]
    if not is_https_or_loopback(issuer):
        problems.append("ATHRIX_SSO_ISSUER must be an https URL "
                        "(http only for localhost).")
    if issuer.endswith("/.well-known/openid-configuration"):
        problems.append("ATHRIX_SSO_ISSUER should be the issuer base "
                        "URL, without /.well-known/... — the app "
                        "appends that path itself.")
    if "login.microsoftonline.com" in issuer and (
            issuer.rstrip("/").endswith(("/common/v2.0", "/organizations/v2.0"))):
        warnings.append("Microsoft issuer uses common/organizations: "
                        "any Microsoft tenant could sign in. Prefer "
                        "https://login.microsoftonline.com/<tenant-id>/v2.0")
    if not is_https_or_loopback(redirect):
        problems.append("ATHRIX_SSO_REDIRECT_URI must be https "
                        "(http only for 127.0.0.1/localhost testing).")
    if not urllib.parse.urlparse(redirect).path.endswith(
            "/api/auth/sso/callback"):
        problems.append("ATHRIX_SSO_REDIRECT_URI path must end with "
                        "/api/auth/sso/callback and match the provider "
                        "registration character-for-character.")
    if env["ATHRIX_SSO_AUTO_PROVISION"] == "1" and not \
            env["ATHRIX_SSO_ALLOWED_DOMAINS"]:
        problems.append("ATHRIX_SSO_AUTO_PROVISION=1 with no "
                        "ATHRIX_SSO_ALLOWED_DOMAINS: nobody can "
                        "auto-provision. Set your email domain(s).")
    if env["ATHRIX_SSO_LINK_BY_EMAIL"] == "1":
        warnings.append("ATHRIX_SSO_LINK_BY_EMAIL=1 links SSO to an "
                        "existing password account on verified email. "
                        "Only keep this if you accept that risk.")
    for k in ("ATHRIX_SSO_AUTO_PROVISION", "ATHRIX_SSO_LINK_BY_EMAIL"):
        if env[k] and env[k] not in ("0", "1"):
            warnings.append(f"{k}={env[k]!r} is not 0/1; the app "
                            "treats anything but '1' as off.")

    if args.online and not problems:
        try:
            doc = fetch_json(issuer + "/.well-known/openid-configuration")
        except (urllib.error.URLError, OSError, ValueError) as e:
            problems.append(f"Discovery fetch failed "
                            f"({type(e).__name__}: {e}). Check the "
                            "issuer URL and outbound network access.")
            doc = None
        if doc is not None:
            if (doc.get("issuer") or "").rstrip("/") != issuer:
                problems.append("Discovery issuer "
                                f"{doc.get('issuer')!r} does not match "
                                "ATHRIX_SSO_ISSUER.")
            for field in ("authorization_endpoint", "token_endpoint",
                          "jwks_uri"):
                if not doc.get(field):
                    problems.append(f"Discovery document is missing "
                                    f"{field}.")
                elif not is_https_or_loopback(doc[field]):
                    problems.append(f"Discovery {field} is not https.")
            algs = doc.get("id_token_signing_alg_values_supported") or []
            if algs and "RS256" not in algs:
                problems.append("Provider does not advertise RS256 ID "
                                "tokens; ATHRIX requires RS256.")
            if doc.get("jwks_uri"):
                try:
                    jwks = fetch_json(doc["jwks_uri"])
                    keys = [k for k in jwks.get("keys", [])
                            if k.get("kty") == "RSA"]
                    if not keys:
                        problems.append("JWKS reachable but contains "
                                        "no RSA keys.")
                    else:
                        print(f"\nOnline: discovery OK, JWKS OK "
                              f"({len(keys)} RSA key(s)).")
                except (urllib.error.URLError, OSError, ValueError) as e:
                    problems.append(f"JWKS fetch failed "
                                    f"({type(e).__name__}: {e}).")

    for w in warnings:
        print("WARN: " + w)
    if problems:
        print("\nFAIL:")
        for p in problems:
            print("  - " + p)
        return 1
    print("\nOK: SSO configuration is complete and consistent"
          + (" (discovery + JWKS verified online)." if args.online
             else " (offline checks only; re-run with --online)."))
    print("NOT yet proven: an actual sign-in. That needs a real "
          "browser login against your tenant — see "
          "docs/sso-live-tenant-guide.md.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
