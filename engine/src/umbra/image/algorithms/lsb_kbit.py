"""k-bit LSB replacement with optimal pixel adjustment (OPAP).

``image.lsb.k2.v1`` / ``image.lsb.k3.v1``: each colour channel carries *k*
bits in its *k* least significant bits (most significant of the *k* first).
Slot ``i`` is bit ``k-1-(i mod k)`` of channel ``i // k``, in raster order.

After replacement, OPAP (Chan & Cheng, 2004) adds or subtracts ``2^k`` when
that brings the value closer to the original without leaving [0, 255]. This
keeps the *k* low bits (so extraction is unchanged) and bounds the error at
``2^(k-1)``, which raises PSNR by about 3 dB at full capacity.

Higher capacity, but more visible and more detectable than 1-bit LSB.
See docs/algorithms/lsb-kbit-adaptive.md.
"""

from __future__ import annotations

from typing import ClassVar

import numpy as np

from .base import Bits, ImageAlgorithm, Pixels


class KBitLSB(ImageAlgorithm):
    k: ClassVar[int]

    def capacity_bits(self, pixels: Pixels) -> int:
        return int(pixels.size) * self.k

    def embed_bits(self, pixels: Pixels, bits: Bits, key: bytes | None = None) -> Pixels:
        self._check_capacity(pixels, bits.size)
        k = self.k
        flat = pixels.reshape(-1).copy()
        n_ch = -(-bits.size // k)
        if n_ch == 0:
            return flat.reshape(pixels.shape)
        # Pad the final channel with its own existing bits so they are kept.
        orig = flat[:n_ch].astype(np.int16)
        shifts = np.arange(k - 1, -1, -1, dtype=np.int16)
        existing = ((orig[:, None] >> shifts) & 1).astype(np.uint8).reshape(-1)
        padded = existing.copy()
        padded[:bits.size] = bits
        values = (padded.reshape(n_ch, k).astype(np.int16) << shifts).sum(axis=1)
        mask = (1 << k) - 1
        new = (orig & ~mask) | values
        # OPAP: move by ±2^k when it reduces the error and stays in range.
        step = 1 << k
        err = new - orig
        up = (err < -(step // 2)) & (new + step <= 255)
        down = (err > step // 2) & (new - step >= 0)
        new = new + np.where(up, step, 0) - np.where(down, step, 0)
        flat[:n_ch] = new.astype(np.uint8)
        return flat.reshape(pixels.shape)

    def extract_bits(self, pixels: Pixels, n_bits: int, key: bytes | None = None) -> Bits:
        self._check_capacity(pixels, n_bits)
        k = self.k
        n_ch = -(-n_bits // k)
        vals = pixels.reshape(-1)[:n_ch].astype(np.int16)
        shifts = np.arange(k - 1, -1, -1, dtype=np.int16)
        return ((vals[:, None] >> shifts) & 1).astype(np.uint8).reshape(-1)[:n_bits]


class TwoBitLSB(KBitLSB):
    id: ClassVar[str] = "image.lsb.k2.v1"
    code: ClassVar[int] = 4
    k: ClassVar[int] = 2
    name: ClassVar[str] = "2-bit LSB (OPAP)"
    summary: ClassVar[str] = (
        "Two bits per colour channel with optimal pixel adjustment. Double the capacity of "
        "1-bit LSB; PSNR around 46 dB at full capacity; easier to detect."
    )


class ThreeBitLSB(KBitLSB):
    id: ClassVar[str] = "image.lsb.k3.v1"
    code: ClassVar[int] = 5
    k: ClassVar[int] = 3
    name: ClassVar[str] = "3-bit LSB (OPAP)"
    summary: ClassVar[str] = (
        "Three bits per colour channel with optimal pixel adjustment. Triple capacity; "
        "PSNR around 40 dB at full capacity; visible in flat regions and easy to detect."
    )
