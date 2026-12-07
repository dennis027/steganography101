from __future__ import annotations

import io

import numpy as np
import pytest
from PIL import Image
from scipy.ndimage import gaussian_filter


def natural_like(h: int, w: int, channels: int = 3, seed: int = 0) -> np.ndarray:
    """Smooth, textured synthetic image with natural-ish local correlation."""
    rng = np.random.default_rng(seed)
    base = gaussian_filter(rng.normal(0, 1, (h, w, channels)), sigma=(4, 4, 0))
    base = (base - base.min()) / (np.ptp(base) + 1e-9)
    grad = np.linspace(0, 1, w)[None, :, None]
    img = 0.6 * base + 0.3 * grad + 0.1 * rng.random((h, w, channels))
    return np.clip(img * 255, 0, 255).astype(np.uint8)


def encode(arr: np.ndarray, fmt: str = "PNG", mode: str | None = None) -> bytes:
    buf = io.BytesIO()
    if arr.ndim == 3 and arr.shape[2] == 1:
        arr = arr[:, :, 0]
    img = Image.fromarray(arr) if mode is None else Image.fromarray(arr).convert(mode)
    img.save(buf, format=fmt)
    return buf.getvalue()


@pytest.fixture
def rgb_png() -> bytes:
    return encode(natural_like(64, 80, 3, seed=1))


@pytest.fixture
def make_png():
    def _make(h: int = 32, w: int = 32, channels: int = 3, seed: int = 0, fmt: str = "PNG") -> bytes:
        return encode(natural_like(h, w, channels, seed), fmt)

    return _make
