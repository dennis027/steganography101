"""Image quality metrics (FR-MET-01, FR-MET-02)."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any

import numpy as np
import numpy.typing as npt

Arr = npt.NDArray[np.uint8]


def mse(a: Arr, b: Arr) -> float:
    if a.shape != b.shape:
        raise ValueError("shape mismatch")
    d = a.astype(np.float64) - b.astype(np.float64)
    return float(np.mean(d * d))


def psnr(a: Arr, b: Arr, max_value: float = 255.0) -> float:
    """Peak signal-to-noise ratio in dB; ``inf`` for identical inputs."""
    m = mse(a, b)
    if m == 0:
        return math.inf
    return float(10.0 * math.log10(max_value * max_value / m))


def ssim(a: Arr, b: Arr) -> float:
    """Mean structural similarity (scikit-image reference implementation)."""
    from skimage.metrics import structural_similarity

    if a.shape != b.shape:
        raise ValueError("shape mismatch")
    if a.ndim == 3 and a.shape[2] == 1:
        a, b = a[:, :, 0], b[:, :, 0]
    min_side = min(a.shape[0], a.shape[1])
    win = min(7, min_side if min_side % 2 else min_side - 1)
    if win < 3:
        return 1.0 if np.array_equal(a, b) else float("nan")
    kwargs: dict[str, Any] = {"data_range": 255, "win_size": win}
    if a.ndim == 3:
        kwargs["channel_axis"] = 2
    return float(structural_similarity(a, b, **kwargs))  # type: ignore[no-untyped-call]


def difference_map(a: Arr, b: Arr, amplify: int = 0) -> Arr:
    """Per-pixel max absolute channel difference, optionally amplified for display.

    ``amplify=0`` returns a binary changed/unchanged map scaled to 0/255.
    """
    d = np.abs(a.astype(np.int16) - b.astype(np.int16))
    if d.ndim == 3:
        d = d.max(axis=2)
    out = np.where(d > 0, 255, 0) if amplify <= 0 else np.clip(d * amplify, 0, 255)
    return np.asarray(out, dtype=np.uint8)


@dataclass(frozen=True)
class ImageQuality:
    mse: float
    psnr_db: float | None  # None == infinite (identical)
    ssim: float | None
    changed_values: int
    changed_pixels: int
    total_values: int
    max_abs_change: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def compare_images(cover: Arr, stego: Arr, with_ssim: bool = True) -> ImageQuality:
    if cover.shape != stego.shape:
        raise ValueError("shape mismatch")
    diff = cover.astype(np.int16) - stego.astype(np.int16)
    changed = diff != 0
    p = psnr(cover, stego)
    return ImageQuality(
        mse=mse(cover, stego),
        psnr_db=None if math.isinf(p) else round(p, 4),
        ssim=round(ssim(cover, stego), 6) if with_ssim else None,
        changed_values=int(changed.sum()),
        changed_pixels=int(changed.reshape(cover.shape[0], cover.shape[1], -1).any(axis=2).sum()),
        total_values=int(cover.size),
        max_abs_change=int(np.abs(diff).max()) if diff.size else 0,
    )
