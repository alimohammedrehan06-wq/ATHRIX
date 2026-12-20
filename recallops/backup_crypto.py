"""Encrypted ATHRIX backups (SEC-12).

Format: magic + salt(16) + nonce(16) + tag(32) + ciphertext.
Key: scrypt(passphrase, salt) -> 64 bytes (enc key + mac key).
Cipher: HMAC-SHA256 counter keystream (same construction family as
recallops.mfa secret encryption), encrypt-then-MAC over
magic|salt|nonce|ciphertext. Tampering or a wrong passphrase fails
the MAC before any plaintext is produced. This protects backup
files at rest; the live SQLite DB still relies on volume/full-disk
encryption (documented deployment gate).
"""
import hashlib
import hmac
import os
import struct

MAGIC = b"ATHRIX-BACKUP-ENC-v1\n"


def _keys(passphrase, salt):
    raw = hashlib.scrypt(passphrase.encode(), salt=salt, n=2 ** 14,
                         r=8, p=1, dklen=64)
    return raw[:32], raw[32:]


def _keystream(key, nonce, length):
    out, counter = b"", 0
    while len(out) < length:
        out += hmac.new(key, b"enc" + nonce
                        + struct.pack(">I", counter),
                        hashlib.sha256).digest()
        counter += 1
    return out[:length]


def encrypt_backup(data: bytes, passphrase: str) -> bytes:
    if not passphrase or len(passphrase) < 12:
        raise ValueError("backup passphrase must be 12+ characters "
                         "(ATHRIX_BACKUP_PASSPHRASE)")
    salt, nonce = os.urandom(16), os.urandom(16)
    enc_key, mac_key = _keys(passphrase, salt)
    cipher = bytes(a ^ b for a, b in
                   zip(data, _keystream(enc_key, nonce, len(data))))
    tag = hmac.new(mac_key, MAGIC + salt + nonce + cipher,
                   hashlib.sha256).digest()
    return MAGIC + salt + nonce + tag + cipher


def decrypt_backup(blob: bytes, passphrase: str) -> bytes:
    head = len(MAGIC)
    if not blob.startswith(MAGIC) or len(blob) < head + 64:
        raise ValueError("not an ATHRIX encrypted backup")
    salt = blob[head:head + 16]
    nonce = blob[head + 16:head + 32]
    tag = blob[head + 32:head + 64]
    cipher = blob[head + 64:]
    enc_key, mac_key = _keys(passphrase, salt)
    expected = hmac.new(mac_key, MAGIC + salt + nonce + cipher,
                        hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected):
        raise ValueError("backup MAC check failed: wrong passphrase "
                         "or corrupted/tampered file")
    return bytes(a ^ b for a, b in
                 zip(cipher, _keystream(enc_key, nonce, len(cipher))))
