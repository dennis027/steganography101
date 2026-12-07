"""Second factor (TOTP, RFC 6238), recovery codes and personal API tokens.

No secret is ever logged or audited. TOTP secrets are encrypted at rest with AES-256-GCM under
a key derived from SECRET_KEY (HKDF-SHA256), so a database dump alone does not reveal them.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
import struct
import time
from typing import Any
from urllib.parse import quote, urlencode

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from django.conf import settings

ISSUER = "Umbra"
STEP = 30
DIGITS = 6
WINDOW = 1  # accept one step either side for clock drift
RECOVERY_CODES = 10
TOKEN_PREFIX = "umb_"


# ---- secret encryption ------------------------------------------------------------------

def _key() -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=b"umbra-2fa-v1",
                info=b"totp-secret").derive(settings.SECRET_KEY.encode())


def encrypt_secret(raw: bytes) -> str:
    nonce = os.urandom(12)
    return base64.b64encode(nonce + AESGCM(_key()).encrypt(nonce, raw, b"totp")).decode()


def decrypt_secret(enc: str) -> bytes:
    blob = base64.b64decode(enc)
    return AESGCM(_key()).decrypt(blob[:12], blob[12:], b"totp")


# ---- TOTP ---------------------------------------------------------------------------------

def new_secret() -> bytes:
    return secrets.token_bytes(20)  # 160 bits, as RFC 4226 recommends


def b32(raw: bytes) -> str:
    return base64.b32encode(raw).decode().rstrip("=")


def hotp(secret: bytes, counter: int, digits: int = DIGITS) -> str:
    mac = hmac.new(secret, struct.pack(">Q", counter), hashlib.sha1).digest()
    off = mac[-1] & 0x0F
    code = (struct.unpack(">I", mac[off:off + 4])[0] & 0x7FFFFFFF) % (10 ** digits)
    return str(code).zfill(digits)


def totp(secret: bytes, at: float | None = None) -> str:
    return hotp(secret, int((time.time() if at is None else at) // STEP))


def verify_totp(secret: bytes, code: str, last_step: int, at: float | None = None) -> int | None:
    """Return the matched time step (to store as last_step), or None. Rejects reuse."""
    code = "".join(ch for ch in code if ch.isdigit())
    if len(code) != DIGITS:
        return None
    now = int((time.time() if at is None else at) // STEP)
    for step in range(now - WINDOW, now + WINDOW + 1):
        if step > last_step and hmac.compare_digest(hotp(secret, step), code):
            return step
    return None


def otpauth_uri(secret: bytes, username: str) -> str:
    label = quote(f"{ISSUER}:{username}")
    return f"otpauth://totp/{label}?" + urlencode(
        {"secret": b32(secret), "issuer": ISSUER, "algorithm": "SHA1", "digits": DIGITS,
         "period": STEP})


# ---- recovery codes -------------------------------------------------------------------------

def _norm(code: str) -> str:
    return "".join(ch for ch in code.lower() if ch.isalnum())


def recovery_hash(code: str) -> str:
    return hashlib.sha256(("umbra-recovery:" + _norm(code)).encode()).hexdigest()


def new_recovery_codes() -> list[str]:
    alphabet = "abcdefghjkmnpqrstuvwxyz23456789"  # no 0/o/1/l/i
    return ["-".join("".join(secrets.choice(alphabet) for _ in range(5)) for _ in range(2))
            for _ in range(RECOVERY_CODES)]


def use_recovery_code(two_factor: Any, code: str) -> bool:
    h = recovery_hash(code)
    remaining = list(two_factor.recovery_hashes or [])
    for i, stored in enumerate(remaining):
        if hmac.compare_digest(stored, h):
            del remaining[i]
            two_factor.recovery_hashes = remaining
            two_factor.save(update_fields=["recovery_hashes"])
            return True
    return False


# ---- API tokens -----------------------------------------------------------------------------

def token_hash(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def new_token() -> tuple[str, str]:
    """(full token shown once, lookup prefix). Format: umb_<prefix>_<secret>."""
    prefix = secrets.token_hex(4)
    return f"{TOKEN_PREFIX}{prefix}_{secrets.token_urlsafe(32)}", prefix
