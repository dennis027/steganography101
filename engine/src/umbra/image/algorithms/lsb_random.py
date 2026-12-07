"""Pseudorandom-order LSB replacement and LSB matching.

``image.lsb.random.v1``: slot *i* is the LSB of carrier position
``π_k(i)``, where ``π_k`` is a keyed Feistel permutation (identity on the
first ``PUBLIC_PREFIX_SLOTS`` slots). Changes are spread over the whole image
instead of clustered at the top, which defeats visual LSB-plane inspection and
sequential chi-square, but **not** pairs-of-values analysis over the whole image.

``image.lsb.matching.v1``: same positions, but when a bit differs from the LSB
the value is changed by ±1 (random sign) instead of flipping the LSB. The
resulting LSB is identical, so extraction is unchanged, but the asymmetric
pairs-of-values artefact of LSB replacement (which chi-square, RS and SPA
exploit) is not created.

See docs/algorithms/lsb-random.md.
"""

from __future__ import annotations

import secrets
from collections.abc import Iterator
from typing import ClassVar

import numpy as np
import numpy.typing as npt

from .base import PUBLIC_PREFIX_SLOTS, Bits, ImageAlgorithm, Pixels
from .permutation import keyed_positions


class RandomLSB(ImageAlgorithm):
    id: ClassVar[str] = "image.lsb.random.v1"
    code: ClassVar[int] = 2
    name: ClassVar[str] = "Pseudorandom LSB"
    summary: ClassVar[str] = (
        "LSB replacement at positions chosen by a password-keyed permutation. Spreads changes "
        "across the image; still detectable by whole-image RS/SPA analysis."
    )
    keyed: ClassVar[bool] = True

    def capacity_bits(self, pixels: Pixels) -> int:
        return int(pixels.size) if pixels.size > PUBLIC_PREFIX_SLOTS else 0

    def _positions(self, pixels: Pixels, n: int, key: bytes | None
                   ) -> Iterator[npt.NDArray[np.int64]]:
        if n <= PUBLIC_PREFIX_SLOTS:
            # The public prefix is the identity and readable without a key.
            yield np.arange(n, dtype=np.int64)
            return
        yield from keyed_positions(int(pixels.size), n, self._require_key(key),
                                   PUBLIC_PREFIX_SLOTS)

    def _write(self, flat: Pixels, pos: npt.NDArray[np.int64], bits: Bits) -> None:
        flat[pos] = (flat[pos] & np.uint8(0xFE)) | bits

    def embed_bits(self, pixels: Pixels, bits: Bits, key: bytes | None = None) -> Pixels:
        self._check_capacity(pixels, bits.size)
        flat = pixels.reshape(-1).copy()
        bits = bits.astype(np.uint8, copy=False)
        start = 0
        for pos in self._positions(pixels, bits.size, key):
            self._write(flat, pos, bits[start:start + pos.size])
            start += pos.size
        return flat.reshape(pixels.shape)

    def extract_bits(self, pixels: Pixels, n_bits: int, key: bytes | None = None) -> Bits:
        self._check_capacity(pixels, n_bits)
        flat = pixels.reshape(-1)
        parts = [flat[pos] & np.uint8(1) for pos in self._positions(pixels, n_bits, key)]
        return (np.concatenate(parts) if parts else np.zeros(0, np.uint8)).astype(np.uint8)


class MatchingLSB(RandomLSB):
    id: ClassVar[str] = "image.lsb.matching.v1"
    code: ClassVar[int] = 3
    name: ClassVar[str] = "LSB matching (±1)"
    extraction_family: ClassVar[str | None] = RandomLSB.id
    summary: ClassVar[str] = (
        "Keyed positions; mismatching values are moved by ±1 at random instead of having their "
        "LSB replaced. Avoids the pairs-of-values artefact that chi-square, RS and SPA detect."
    )

    def _write(self, flat: Pixels, pos: npt.NDArray[np.int64], bits: Bits) -> None:
        cur = flat[pos]
        change = (cur & np.uint8(1)) != bits
        if not change.any():
            return
        idx = pos[change]
        vals = flat[idx].astype(np.int16)
        rng = np.random.default_rng(secrets.randbits(128))
        step = np.where(rng.integers(0, 2, idx.size, dtype=np.int8) == 1, 1, -1).astype(np.int16)
        step[vals == 0] = 1
        step[vals == 255] = -1
        flat[idx] = (vals + step).astype(np.uint8)
