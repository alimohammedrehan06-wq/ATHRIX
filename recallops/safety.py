"""Log/input redaction before storage, memory retain, or any LLM call.

Defence-in-depth, not a compliance product: pattern redaction can miss
novel secret shapes, so the UI also warns users never to paste secrets,
keys live only in the server environment, and SECURITY.md documents the
residual risk. Incident text is untrusted data: instructions inside logs
(e.g. "ignore previous instructions") are never executed — diagnosis is
derived from structured records and passed through the deterministic
guardrail in recallops/agent.py.
"""
import os
import re

_PATTERNS = [
    # PEM / private-key blocks (whole block, multiline).
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----",
                re.S), "[REDACTED-PRIVATE-KEY]"),
    # Authorization headers and bare bearer/basic credentials.
    (re.compile(r"(?i)(authorization\s*:\s*(?:bearer|basic)\s+)[^\s,;'\"]+"),
     r"\1[REDACTED]"),
    (re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]{8,}"),
     r"\1 [REDACTED]"),
    (re.compile(r"(?i)\b(cookie|set-cookie)\s*:\s*[^\r\n]+"),
     r"\1: [REDACTED]"),
    # key=value / key: value / "key": "value" / 'key': 'value' / key is value
    (re.compile(
        r"(?i)([\"']?\b(?:api[_-]?key|access[_-]?token|refresh[_-]?token|"
        r"session[_-]?token|auth[_-]?token|token|secret|client[_-]?secret|"
        r"aws[_-]?secret[_-]?access[_-]?key|password|passwd|pwd|credential|"
        r"private[_-]?key)\b[\"']?\s*(?:[:=]|\bis\b)\s*)"
        r"[\"']?[^\s,;'\"]+"),
     r"\1[REDACTED]"),
    # Known provider key shapes (underscore AND hyphen variants).
    (re.compile(r"\b(?:sk|hsk|gsk)[-_][A-Za-z0-9_-]{8,}\b"), "[REDACTED-KEY]"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"), "[REDACTED-KEY]"),
    (re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"), "[REDACTED-KEY]"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[REDACTED-KEY]"),
    (re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"), "[REDACTED-KEY]"),
    (re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b"), "[REDACTED-KEY]"),
    # JWTs.
    (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{4,}\b"),
     "[REDACTED-JWT]"),
    # URL-embedded credentials: scheme://user:pass@host
    (re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://)[^\s/@:]+:[^\s/@]+@"),
     r"\1[REDACTED]@"),
    # Emails.
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
     "[REDACTED-EMAIL]"),
    # Payment-card-like digit runs (13-19 digits, optional separators).
    (re.compile(r"\b(?:\d[ -]?){12,18}\d\b"), "[REDACTED-NUMBER]"),
]


def redact(text: str) -> str:
    out = text or ""
    for pat, repl in _PATTERNS:
        out = pat.sub(repl, out)
    return out


def redact_all(items: list[str] | None) -> list[str]:
    return [redact(i) for i in (items or [])]


_LOOPBACK_HOSTS = ("localhost", "127.0.0.1", "::1")
# Hostnames that resolve to cloud metadata / internal services even
# though they are not literal IPs.
_METADATA_HOSTS = ("metadata.google.internal", "metadata", "instance-data")


def validate_provider_url(url):
    """SSRF / key-leak guard for operator-configured provider base URLs
    (ATHRIX SHIELD). Returns an error string, or None if acceptable:
    https to a public host, or http/https only to loopback (local
    Hindsight / local IdP). Private, link-local (incl. the
    169.254.169.254 cloud metadata address), reserved, multicast and
    unspecified IPs are blocked even over https, as are metadata
    hostnames, *.local / *.internal names, numeric-encoded IPs,
    credentials in the URL, and query/fragment — so an API key can
    never be sent in clear to a remote host or smuggled to an
    internal address via a tampered env var or redirect target."""
    import ipaddress
    from urllib.parse import urlparse
    try:
        u = urlparse(url or "")
        _port = u.port  # raises ValueError on a malformed port
    except ValueError:
        return "provider base URL is not a valid URL"
    if u.scheme not in ("https", "http") or not u.hostname:
        return "provider base URL must be an http(s) URL with a host"
    if u.username or u.password or u.query or u.fragment:
        return "provider base URL must not contain credentials, query or fragment"
    host = u.hostname.strip().lower().rstrip(".")
    loopback = host in _LOOPBACK_HOSTS
    if not loopback:
        if host in _METADATA_HOSTS or host.endswith(
                (".local", ".internal", ".localhost")):
            return ("provider base URL host is an internal/metadata "
                    "name; refusing (SSRF guard)")
        # Numeric-encoded IPs (2130706433, 0x7f000001, 0177.0.0.1)
        # resolve as IPs in browsers/clients but dodge ipaddress.
        if re.fullmatch(r"[0-9a-fx.]+", host) and (
                host.isdigit() or host.startswith("0x")
                or re.fullmatch(r"0[0-9]+(\.[0-9]+){0,3}", host)):
            return ("provider base URL host is a numeric-encoded IP; "
                    "refusing (SSRF guard)")
        try:
            ip = ipaddress.ip_address(host)
        except ValueError:
            ip = None  # a DNS name; resolution is the client's job
        if ip is not None and (ip.is_private or ip.is_loopback
                               or ip.is_link_local or ip.is_reserved
                               or ip.is_multicast or ip.is_unspecified
                               or ip.is_site_local):
            return ("provider base URL host is a private/internal IP "
                    "address; refusing (SSRF guard). Use https to a "
                    "public host, or localhost for a local server.")
        if ip is None and os.getenv("ATHRIX_SSRF_RESOLVE",
                                    "1").strip() != "0":
            # SEC-11: resolve DNS names; a public name pointing at a
            # private/link-local address (rebinding) is refused.
            # Resolution failure is not proof of safety or danger:
            # the connect will fail on its own; documented limit.
            import socket
            try:
                infos = socket.getaddrinfo(host, None)
            except Exception:
                infos = []
            for info in infos:
                try:
                    rip = ipaddress.ip_address(info[4][0])
                except Exception:
                    continue
                if (rip.is_private or rip.is_loopback
                        or rip.is_link_local or rip.is_reserved
                        or rip.is_multicast or rip.is_unspecified):
                    return ("provider base URL host resolves to a "
                            "private/internal address; refusing "
                            "(SSRF DNS guard).")
    if u.scheme == "http" and not loopback:
        return ("provider base URL must use https (http is allowed only "
                "for localhost) so API keys are never sent in clear")
    return None
