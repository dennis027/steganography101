"""Visual image-in-image hiding by bit-plane substitution (FR-IMG-08, demonstration mode).

The ``k`` most significant bits of the secret image replace the ``k`` least
significant bits of the cover. Revealing shifts the low bits back up. This is
the classic "hidden picture" demonstration: the secret survives as a
lower-fidelity image, there is no container, encryption or integrity check, and
it is very easy to detect (k ≥ 2 produces visible LSB structure).

For exact, encrypted image-in-image hiding, embed the image *file* as a file
payload via the pipeline instead.
"""

from __future__ import annotations

import numpy as np
from PIL import Image

from ..core.errors import InvalidParameter
from .algorithms.base import Pixels
from .io import LoadedImage


def _fit_secret(secret: LoadedImage, height: int, width: int, channels: int) -> Pixels:
    px: Pixels = secret.pixels
    if channels == 3 and px.shape[2] == 1:
        px = np.repeat(px, 3, axis=2)
    elif channels == 1 and px.shape[2] == 3:
        px = np.asarray(Image.fromarray(px).convert("L"), dtype=np.uint8)[:, :, None]
    if px.shape[:2] != (height, width):
        mode = "L" if px.shape[2] == 1 else "RGB"
        img = Image.fromarray(px[:, :, 0] if mode == "L" else px, mode=mode)
        img = img.resize((width, height), Image.Resampling.LANCZOS)
        px = np.asarray(img, dtype=np.uint8)
        if px.ndim == 2:
            px = px[:, :, None]
    return px


def hide_image(cover: LoadedImage, secret: LoadedImage, bits: int = 3) -> LoadedImage:
    """Return a stego image whose low ``bits`` bits carry the secret's high bits.

    The secret is resized to the cover dimensions if they differ.
    """
    if not 1 <= bits <= 4:
        raise InvalidParameter("bits must be between 1 and 4")
    secret_px = _fit_secret(secret, cover.height, cover.width, cover.channels)
    low_mask = np.uint8((1 << bits) - 1)
    stego = (cover.pixels & np.uint8(~low_mask & 0xFF)) | (secret_px >> np.uint8(8 - bits))
    return cover.with_pixels(stego.astype(np.uint8))


def reveal_image(stego: LoadedImage, bits: int = 3) -> Pixels:
    """Recover the approximate secret image from the low ``bits`` bits."""
    if not 1 <= bits <= 4:
        raise InvalidParameter("bits must be between 1 and 4")
    low = stego.pixels & np.uint8((1 << bits) - 1)
    return (low << np.uint8(8 - bits)).astype(np.uint8)
