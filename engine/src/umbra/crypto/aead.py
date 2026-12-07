"""AES-256-GCM authenticated encryption (FR-CRY-03, FR-CRY-04).

``open_`` returns plaintext only after the authentication tag has been verified;
on failure no plaintext bytes are released (the ``cryptography`` AESGCM API is
all-or-nothing).
"""

from __future__ import annotations

import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from ..core.errors import AuthenticationFailed, InvalidParameter

NONCE_LEN = 12
TAG_LEN = 16
KEY_LEN = 32


def new_nonce() -> bytes:
    return os.urandom(NONCE_LEN)


def seal(key: bytes, nonce: bytes, plaintext: bytes, aad: bytes) -> bytes:
    if len(key) != KEY_LEN or len(nonce) != NONCE_LEN:
        raise InvalidParameter("Invalid key or nonce length")
    return AESGCM(key).encrypt(nonce, plaintext, aad)


def open_(key: bytes, nonce: bytes, ciphertext: bytes, aad: bytes) -> bytes:
    if len(key) != KEY_LEN or len(nonce) != NONCE_LEN:
        raise InvalidParameter("Invalid key or nonce length")
    if len(ciphertext) < TAG_LEN:
        raise AuthenticationFailed()
    try:
        return AESGCM(key).decrypt(nonce, ciphertext, aad)
    except InvalidTag:
        raise AuthenticationFailed() from None
