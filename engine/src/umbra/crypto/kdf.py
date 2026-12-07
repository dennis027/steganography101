"""Argon2id password-based key derivation (FR-CRY-02, RFC 9106)."""

from __future__ import annotations

import threading
import unicodedata

from argon2.low_level import Type, hash_secret_raw

from ..core.container import DecoderLimits, KdfParams
from ..core.errors import InvalidParameter, ResourceLimitExceeded

MASTER_KEY_LEN = 32
SALT_LEN = 16
DEFAULT_PARAMS = KdfParams(m_kib=65536, t=3, p=4)

# Process-wide cap on concurrent Argon2 evaluations (memory-hard: 64 MiB each).
_KDF_SLOTS = threading.BoundedSemaphore(2)


def set_kdf_concurrency(n: int) -> None:
    global _KDF_SLOTS
    _KDF_SLOTS = threading.BoundedSemaphore(max(1, n))


def normalise_password(password: str) -> bytearray:
    if not isinstance(password, str) or password == "":
        raise InvalidParameter("A non-empty password is required")
    return bytearray(unicodedata.normalize("NFC", password).encode("utf-8"))


def check_params(params: KdfParams, limits: DecoderLimits | None = None) -> None:
    limits = limits or DecoderLimits()
    if not (limits.kdf_m_kib_min <= params.m_kib <= limits.kdf_m_kib_max
            and 1 <= params.t <= limits.kdf_t_max and 1 <= params.p <= limits.kdf_p_max):
        raise ResourceLimitExceeded("Key-derivation parameters are outside the allowed bounds")
    if params.m_kib < 8 * params.p:
        raise InvalidParameter("Argon2 memory must be at least 8*p KiB")


def derive_master_key(password: str, salt: bytes, params: KdfParams = DEFAULT_PARAMS,
                      limits: DecoderLimits | None = None) -> bytes:
    """Argon2id(password, salt) → 32-byte master key. The password buffer is zeroed after use.

    Note: Python cannot guarantee secure erasure of the original ``str``; this is a
    best-effort measure documented in the threat model (#7).
    """
    if len(salt) != SALT_LEN:
        raise InvalidParameter("Salt must be 16 bytes")
    check_params(params, limits)
    secret = normalise_password(password)
    try:
        with _KDF_SLOTS:
            return hash_secret_raw(bytes(secret), salt, time_cost=params.t,
                                   memory_cost=params.m_kib, parallelism=params.p,
                                   hash_len=MASTER_KEY_LEN, type=Type.ID)
    finally:
        for i in range(len(secret)):
            secret[i] = 0
