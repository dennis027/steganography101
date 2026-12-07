"""Edge-adaptive LSB replacement (``image.lsb.adaptive.v1``).

Only channels in textured regions carry bits, because changes there are less
visible and harder to model than in flat areas (sky, walls, skin).

Texture is measured on the **7 most significant bits**, which LSB replacement
never changes. The extractor therefore recomputes exactly the same set of
carrier positions from the stego image, without side information:

    v = value >> 1
    c = |v - v_right| + |v - v_down| + |v - v_left| + |v - v_up|   (per channel, edge-replicated)
    carrier  ⇔  c >= THRESHOLD

Slots are the carrier channels in raster order. Capacity depends on the image
and is reported before embedding. Not keyed; for keyed scattering combine the
idea with the pseudorandom algorithm (planned).
See docs/algorithms/lsb-kbit-adaptive.md.
"""

from __future__ import annotations

from typing import ClassVar

import numpy as np
import numpy.typing as npt

from .base import Bits, ImageAlgorithm, Pixels

THRESHOLD = 6


def carrier_mask(pixels: Pixels, threshold: int = THRESHOLD) -> npt.NDArray[np.bool_]:
    """Channels whose 7-MSB neighbourhood is textured enough to carry a bit."""
    v = (pixels >> 1).astype(np.int16)
    p = np.pad(v, ((1, 1), (1, 1), (0, 0)), mode="edge")
    c = (np.abs(v - p[1:-1, 2:]) + np.abs(v - p[2:, 1:-1])
         + np.abs(v - p[1:-1, :-2]) + np.abs(v - p[:-2, 1:-1]))
    mask: npt.NDArray[np.bool_] = c >= threshold
    return mask


class AdaptiveLSB(ImageAlgorithm):
    id: ClassVar[str] = "image.lsb.adaptive.v1"
    code: ClassVar[int] = 6
    name: ClassVar[str] = "Edge-adaptive LSB"
    summary: ClassVar[str] = (
        "LSB replacement only in textured regions, chosen from the 7 most significant bits so the "
        "extractor finds the same positions. Lower, image-dependent capacity; flat areas are "
        "left untouched."
    )

    def _positions(self, pixels: Pixels) -> npt.NDArray[np.intp]:
        return np.flatnonzero(carrier_mask(pixels).reshape(-1))

    def capacity_bits(self, pixels: Pixels) -> int:
        return int(np.count_nonzero(carrier_mask(pixels)))

    def embed_bits(self, pixels: Pixels, bits: Bits, key: bytes | None = None) -> Pixels:
        pos = self._positions(pixels)
        if bits.size > pos.size:
            self._check_capacity(pixels, bits.size)
        flat = pixels.reshape(-1).copy()
        p = pos[:bits.size]
        flat[p] = (flat[p] & np.uint8(0xFE)) | bits.astype(np.uint8, copy=False)
        return flat.reshape(pixels.shape)

    def extract_bits(self, pixels: Pixels, n_bits: int, key: bytes | None = None) -> Bits:
        pos = self._positions(pixels)
        if n_bits > pos.size:
            self._check_capacity(pixels, n_bits)
        return (pixels.reshape(-1)[pos[:n_bits]] & np.uint8(1)).astype(np.uint8)
