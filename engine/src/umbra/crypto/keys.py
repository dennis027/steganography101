"""Key separation via HKDF-SHA256 (FR-CRY-07)."""

from __future__ import annotations

from dataclasses import dataclass

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

INFO_AEAD = b"umbra/v1/aead"
INFO_PERM = b"umbra/v1/perm"
INFO_LENMASK = b"umbra/v1/lenmask"


def hkdf(master: bytes, info: bytes, length: int) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=None, info=info).derive(master)


@dataclass(frozen=True)
class DerivedKeys:
    enc: bytes      # AES-256-GCM key
    perm: bytes     # seed for keyed slot ordering
    len_mask: bytes  # stealth-profile length mask (4 bytes)

    def __repr__(self) -> str:  # never print key material
        return "DerivedKeys(<redacted>)"


def derive_keys(master: bytes) -> DerivedKeys:
    return DerivedKeys(
        enc=hkdf(master, INFO_AEAD, 32),
        perm=hkdf(master, INFO_PERM, 32),
        len_mask=hkdf(master, INFO_LENMASK, 4),
    )
