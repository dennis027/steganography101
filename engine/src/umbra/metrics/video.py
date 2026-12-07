"""Distortion between cover and stego frames (all frames, all RGB values)."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any

import numpy as np
import numpy.typing as npt


@dataclass(frozen=True)
class VideoQuality:
    mse: float
    psnr_db: float | None  # None when identical
    changed_values: int
    total_values: int
    max_abs_change: int
    frames_changed: int
    frames_total: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def compare_video(cover: npt.NDArray[np.uint8], stego: npt.NDArray[np.uint8]) -> VideoQuality:
    if cover.shape != stego.shape:
        raise ValueError("shape mismatch")
    d = cover.astype(np.int16) - stego.astype(np.int16)
    changed = d != 0
    mse = float(np.mean(d.astype(np.float64) ** 2))
    psnr = None if mse == 0 else 10 * math.log10(255.0**2 / mse)
    per_frame = changed.reshape(cover.shape[0], -1).any(axis=1)
    return VideoQuality(mse, psnr, int(changed.sum()), int(d.size),
                        int(np.abs(d).max()) if d.size else 0, int(per_frame.sum()),
                        int(cover.shape[0]))
