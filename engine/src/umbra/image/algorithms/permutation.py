"""Keyed pseudorandom permutation of carrier slots.

A balanced Feistel network over ``w``-bit integers, with cycle-walking to
restrict it to an arbitrary domain ``[0, n)``. Properties the pipeline relies on:

* **Bijective**: every carrier position is used at most once.
* **Prefix-consistent**: ``index(i)`` depends only on ``i``, so reading the
  first *k* slots gives the same positions whatever the payload length.
* **O(k) memory**: positions are computed on demand, in chunks, without
  materialising a permutation of the whole image.

The round function is a keyed 64-bit mixer (splitmix64 finaliser) whose round
keys come from HMAC-SHA256 over the HKDF ``perm`` key. Its job is to scatter
payload bits so that they are not clustered at the start of the image.
**It is not a confidentiality mechanism**: confidentiality comes from AES-GCM.
See docs/algorithms/lsb-random.md.
"""

from __future__ import annotations

import hashlib
import hmac
import struct
from collections.abc import Iterator

import numpy as np
import numpy.typing as npt

U64 = npt.NDArray[np.uint64]

ROUNDS = 8
_LABEL = b"umbra/feistel/v1"
_C1 = np.uint64(0x9E3779B97F4A7C15)
_C2 = np.uint64(0xBF58476D1CE4E5B9)
_C3 = np.uint64(0x94D049BB133111EB)
CHUNK = 1 << 20
_S30, _S27, _S31 = np.uint64(30), np.uint64(27), np.uint64(31)


class FeistelPermutation:
    def __init__(self, key: bytes, domain: int, rounds: int = ROUNDS) -> None:
        if domain < 1:
            raise ValueError("domain must be positive")
        if not key:
            raise ValueError("key required")
        self.domain = int(domain)
        bits = max(2, (self.domain - 1).bit_length())
        bits += bits & 1
        self._half = np.uint64(bits // 2)
        self._mask = np.uint64((1 << (bits // 2)) - 1)
        self._keys = [
            np.uint64(struct.unpack(">Q", hmac.new(
                key, _LABEL + struct.pack(">QB", self.domain, r), hashlib.sha256
            ).digest()[:8])[0])
            for r in range(rounds)
        ]

    def _round(self, r: U64, k: np.uint64) -> U64:
        z = r ^ k
        z *= _C1
        z ^= z >> _S30
        z *= _C2
        z ^= z >> _S27
        z *= _C3
        z ^= z >> _S31
        z &= self._mask
        return z

    def _encrypt(self, x: U64) -> U64:
        left = x >> self._half
        right = x & self._mask
        for k in self._keys:
            left ^= self._round(right, k)
            left, right = right, left
        out: U64 = (left << self._half) | right
        return out

    def map(self, idx: npt.ArrayLike) -> U64:
        """Apply the permutation to indices in ``[0, domain)``."""
        x = np.asarray(idx, dtype=np.uint64)
        if x.size and int(x.max()) >= self.domain:
            raise ValueError("index outside the permutation domain")
        y = self._encrypt(x)
        bad = y >= self.domain
        while bad.any():  # cycle-walking: expected < 2 extra rounds per element
            y[bad] = self._encrypt(y[bad])
            bad = y >= self.domain
        return y


def keyed_positions(total_slots: int, n: int, key: bytes,
                    public_prefix: int) -> Iterator[npt.NDArray[np.int64]]:
    """Yield, in chunks, the carrier position of slots ``0..n-1``.

    Slots below ``public_prefix`` are the identity (readable before the key is
    known); the rest are a keyed permutation of ``[public_prefix, total_slots)``.
    """
    if n <= 0:
        return
    head = min(n, public_prefix)
    yield np.arange(head, dtype=np.int64)
    if n <= public_prefix:
        return
    perm = FeistelPermutation(key, total_slots - public_prefix)
    for start in range(0, n - public_prefix, CHUNK):
        stop = min(start + CHUNK, n - public_prefix)
        idx = np.arange(start, stop, dtype=np.uint64)
        yield perm.map(idx).astype(np.int64) + public_prefix
