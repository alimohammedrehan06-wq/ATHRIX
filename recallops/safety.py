"""Log/input redaction before storage, memory retain, or any LLM call.

Defence-in-depth, not a compliance product: pattern redaction can miss
novel secret shapes, so the UI also warns users never to paste secrets,
keys live only in the server environment, and SECURITY.md documents the
residual risk. Incident text is untrusted data: instructions inside logs
(e.g. "ignore previous instructions") are never executed — diagnosis is
derived from structured records and passed through the deterministic
guardrail in recallops/agent.py.
"""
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


def validate_provider_url(url):
    """SSRF / key-leak guard for operator-configured provider base URLs.
    Returns an error string, or None if acceptable: https anywhere, or
    http only to loopback (local Hindsight). No userinfo/query/fragment,
    so an API key can never be sent in clear to a remote host or smuggled
    to an internal metadata address via a tampered env var."""
    from urllib.parse import urlparse
    try:
        u = urlparse(url or "")
    except ValueError:
        return "provider base URL is not a valid URL"
    if u.scheme not in ("https", "http") or not u.hostname:
        return "provider base URL must be an http(s) URL with a host"
    if u.username or u.password or u.query or u.fragment:
        return "provider base URL must not contain credentials, query or fragment"
    loopback = u.hostname in ("localhost", "127.0.0.1", "::1")
    if u.scheme == "http" and not loopback:
        return ("provider base URL must use https (http is allowed only "
                "for localhost) so API keys are never sent in clear")
    return None
