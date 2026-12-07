"""Payload compression with bomb-safe decompression (FR-CRY-01, threat #11)."""

from __future__ import annotations

import zlib

from ..core.container import Compression
from ..core.errors import PayloadCorrupt, ResourceLimitExceeded


def maybe_compress(data: bytes, enabled: bool = True) -> tuple[bytes, Compression]:
    """Compress with zlib only if it actually reduces size."""
    if not enabled or len(data) < 32:
        return data, Compression.NONE
    packed = zlib.compress(data, 9)
    if len(packed) < len(data):
        return packed, Compression.ZLIB
    return data, Compression.NONE


def decompress(data: bytes, method: Compression, expected_size: int, max_size: int) -> bytes:
    if method == Compression.NONE:
        return data
    if expected_size > max_size:
        raise ResourceLimitExceeded("Declared payload size exceeds the limit")
    d = zlib.decompressobj()
    try:
        out = d.decompress(data, expected_size + 1)
    except zlib.error as exc:
        raise PayloadCorrupt("Compressed payload is corrupt") from exc
    if len(out) != expected_size or d.unconsumed_tail or not d.eof:
        raise PayloadCorrupt("Decompressed size does not match the declared size")
    return out
