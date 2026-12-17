"""Log/input redaction before storage, memory retain, or any LLM call.

Starter redactor, not a compliance product. Incident text is untrusted
data: instructions inside logs (e.g. "ignore previous instructions")
are never executed — diagnosis is derived from structured records and
passed through the deterministic guardrail in backend/agent.py.
"""
import re

_PATTERNS = [
    (re.compile(r"(?i)(authorization\s*:\s*(?:bearer|basic)\s+)[^\s,;]+"), r"\1[REDACTED]"),
    (re.compile(r"(?i)\b(api[_-]?key|token|secret|password|passwd|credential)\s*[:=]\s*[^\s,;'\"]+"),
     r"\1=[REDACTED]"),
    (re.compile(r"\b(?:sk|hsk|gsk)-[A-Za-z0-9_-]{8,}\b"), "[REDACTED-KEY]"),
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[REDACTED-EMAIL]"),
    (re.compile(r"\b(?:\d[ -]?){15}\d\b"), "[REDACTED-NUMBER]"),
]


def redact(text: str) -> str:
    out = text or ""
    for pat, repl in _PATTERNS:
        out = pat.sub(repl, out)
    return out


def redact_all(items: list[str] | None) -> list[str]:
    return [redact(i) for i in (items or [])]
