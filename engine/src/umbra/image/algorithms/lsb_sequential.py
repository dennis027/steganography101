"""Sequential LSB replacement (image.lsb.sequential.v1).

Slots are the colour channels in canonical order: row-major, then channel
(R, G, B for colour images; L for grayscale). Alpha is never used. Bit *i*
replaces the least significant bit of slot *i*.

See docs/algorithms/lsb-sequential.md.
"""

from __future__ import annotations

from typing import ClassVar

import numpy as np

from .base import Bits, ImageAlgorithm, Pixels


class SequentialLSB(ImageAlgorithm):
    id: ClassVar[str] = "image.lsb.sequential.v1"
    code: ClassVar[int] = 1
    name: ClassVar[str] = "Sequential LSB"
    summary: ClassVar[str] = (
        "Replaces the least significant bit of each colour channel in raster order. "
        "Maximum capacity, invisible changes, trivially detected by chi-square analysis."
    )

    def capacity_bits(self, pixels: Pixels) -> int:
        return int(pixels.size)

    def embed_bits(self, pixels: Pixels, bits: Bits, key: bytes | None = None) -> Pixels:
        self._check_capacity(pixels, bits.size)
        flat = pixels.reshape(-1).copy()
        n = bits.size
        flat[:n] = (flat[:n] & np.uint8(0xFE)) | bits.astype(np.uint8, copy=False)
        return flat.reshape(pixels.shape)

    def extract_bits(self, pixels: Pixels, n_bits: int, key: bytes | None = None) -> Bits:
        self._check_capacity(pixels, n_bits)
        return (pixels.reshape(-1)[:n_bits] & np.uint8(1)).astype(np.uint8)
