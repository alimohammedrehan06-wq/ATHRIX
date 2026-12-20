"""TOTP multi-factor authentication primitives (stdlib only).

- RFC 6238 TOTP (HMAC-SHA1, 30 s step, 6 digits) -- what authenticator
  apps (Google Authenticator, Microsoft Authenticator, 1Password, ...)
  implement. Verification accepts a +/-1 step clock-skew window and the
  caller persists the accepted counter so a code cannot be replayed.
- The TOTP secret must be recoverable server-side (unlike a password),
  so it is stored ENCRYPTED, never in plaintext: encrypt-then-MAC with
  an HMAC-SHA256 keystream (counter mode) and an HMAC tag, keyed from
  ``ATHRIX_MFA_ENCRYPTION_KEY`` when set, else from a random key file
  created owner-only (0600) beside the database. A database-only leak
  therefore does not reveal MFA secrets; losing BOTH the database and
  the key means users re-enrol (recovery codes still work). In
  production set the env key from a secrets manager and back it up
  separately from the database. See SECURITY.md.
- Recovery codes are random, shown once, and stored only as SHA-256
  hashes; each works exactly once.
"""
import base64
import hashlib
import hmac
import os
import secrets
import struct
import time
from pathlib import Path
from urllib.parse import quote

STEP_SECONDS = 30
DIGITS = 6
ISSUER = "ATHRIX"


def new_secret():
    """160-bit secret, base32 (the format authenticator apps expect)."""
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _secret_bytes(secret_b32):
    s = "".join((secret_b32 or "").split()).upper().rstrip("=")
    s += "=" * (-len(s) % 8)
    return base64.b32decode(s)


def totp_at(secret_b32, counter):
    digest = hmac.new(_secret_bytes(secret_b32),
                      struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code = (struct.unpack(">I", digest[offset:offset + 4])[0]
            & 0x7FFFFFFF) % (10 ** DIGITS)
    return f"{code:0{DIGITS}d}"


def verify_totp(secret_b32, code, last_counter=-1, now=None):
    """Return the accepted counter, or None. Codes at or before
    ``last_counter`` are rejected (replay protection)."""
    code = "".join((code or "").split())
    if len(code) != DIGITS or not code.isdigit():
        return None
    counter = int((time.time() if now is None else now) // STEP_SECONDS)
    for candidate in (counter, counter - 1, counter + 1):
        if candidate <= last_counter:
            continue
        if hmac.compare_digest(totp_at(secret_b32, candidate), code):
            return candidate
    return None


def otpauth_uri(secret_b32, account):
    label = quote(f"{ISSUER}:{account}", safe="")
    return (f"otpauth://totp/{label}?secret={secret_b32}"
            f"&issuer={quote(ISSUER)}&algorithm=SHA1&digits={DIGITS}"
            f"&period={STEP_SECONDS}")


# ---------------- secret encryption at rest ----------------

def _key(db_path):
    env = os.getenv("ATHRIX_MFA_ENCRYPTION_KEY", "").strip()
    if env:
        # Any passphrase works; production should use a long random value
        # from a secrets manager. Hashed to a 256-bit key.
        return hashlib.sha256(
            b"project-k-mfa-v1\x00" + env.encode()).digest()
    key_file = Path(db_path).with_suffix(".mfa-key")
    try:
        raw = base64.b64decode(key_file.read_bytes().strip())
        if len(raw) >= 32:
            return hashlib.sha256(b"project-k-mfa-v1\x00" + raw).digest()
    except OSError:
        pass
    if os.getenv("ATHRIX_ENV", "").strip().lower() in (
            "production", "hosted", "prod"):
        # SEC-12 fail closed: hosted MFA key must come from a
        # secrets manager, never a new file beside the database.
        raise RuntimeError(
            "ATHRIX_MFA_ENCRYPTION_KEY must be set in production "
            "(secrets manager); refusing to create a key file "
            "beside the database")
    raw = secrets.token_bytes(32)
    fd = os.open(key_file, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600)
    try:
        os.write(fd, base64.b64encode(raw))
    finally:
        os.close(fd)
    try:
        os.chmod(key_file, 0o600)
    except OSError:
        pass  # Windows ACLs; documented in SECURITY.md
    return hashlib.sha256(b"project-k-mfa-v1\x00" + raw).digest()


def _keystream(key, nonce, length):
    out, counter = b"", 0
    while len(out) < length:
        out += hmac.new(key, b"enc" + nonce + struct.pack(">I", counter),
                        hashlib.sha256).digest()
        counter += 1
    return out[:length]


def encrypt_secret(db_path, plaintext):
    key = _key(db_path)
    nonce = secrets.token_bytes(16)
    data = plaintext.encode()
    cipher = bytes(a ^ b for a, b in zip(data, _keystream(key, nonce,
                                                           len(data))))
    tag = hmac.new(key, b"tag" + nonce + cipher, hashlib.sha256).digest()
    return "v1:" + base64.b64encode(nonce + tag + cipher).decode()


def decrypt_secret(db_path, stored):
    if not stored or not stored.startswith("v1:"):
        raise ValueError("unrecognised MFA secret format")
    blob = base64.b64decode(stored[3:])
    nonce, tag, cipher = blob[:16], blob[16:48], blob[48:]
    key = _key(db_path)
    expected = hmac.new(key, b"tag" + nonce + cipher,
                        hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected):
        raise ValueError("MFA secret failed its integrity check "
                         "(wrong encryption key?)")
    plain = bytes(a ^ b for a, b in zip(cipher, _keystream(key, nonce,
                                                            len(cipher))))
    return plain.decode()


# ---------------- recovery codes ----------------

def new_recovery_codes(count=10):
    codes = []
    for _ in range(count):
        raw = base64.b32encode(secrets.token_bytes(10)).decode().rstrip("=")
        codes.append(f"{raw[:4]}-{raw[4:8]}-{raw[8:12]}-{raw[12:16]}")
    return codes


def recovery_code_hash(code):
    normalised = "".join((code or "").split()).replace("-", "").upper()
    return hashlib.sha256(
        b"project-k-recovery-v1\x00" + normalised.encode()).hexdigest()
