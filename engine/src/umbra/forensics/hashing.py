"""Streaming cryptographic hashes for evidence and payload integrity."""

from __future__ import annotations

import hashlib
from collections.abc import Iterable
from dataclasses import dataclass
from typing import BinaryIO

CHUNK = 1024 * 1024


@dataclass(frozen=True)
class Digests:
    sha256: str
    md5: str  # interoperability with legacy forensic tools only; not a security control
    size: int


def digest_bytes(data: bytes) -> Digests:
    return Digests(hashlib.sha256(data).hexdigest(), hashlib.md5(data, usedforsecurity=False)
                   .hexdigest(), len(data))


def digest_stream(stream: BinaryIO | Iterable[bytes]) -> Digests:
    sha = hashlib.sha256()
    md5 = hashlib.md5(usedforsecurity=False)
    size = 0
    chunks: Iterable[bytes] = (
        iter(lambda: stream.read(CHUNK), b"") if hasattr(stream, "read") else stream
    )
    for chunk in chunks:
        sha.update(chunk)
        md5.update(chunk)
        size += len(chunk)
    return Digests(sha.hexdigest(), md5.hexdigest(), size)
