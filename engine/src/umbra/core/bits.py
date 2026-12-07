"""Vectorised conversions between bytes and bit arrays (MSB-first)."""

from __future__ import annotations

import numpy as np
import numpy.typing as npt

BitArray = npt.NDArray[np.uint8]


def bytes_to_bits(data: bytes) -> BitArray:
    """Return a uint8 array of 0/1 values, most significant bit first."""
    return np.unpackbits(np.frombuffer(data, dtype=np.uint8))


def bits_to_bytes(bits: npt.NDArray[np.integer]) -> bytes:
    """Pack a 0/1 array (length must be a multiple of 8) into bytes."""
    if bits.size % 8:
        raise ValueError("bit count must be a multiple of 8")
    return np.packbits(bits.astype(np.uint8, copy=False)).tobytes()
