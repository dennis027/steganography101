"""Audio distortion metrics.

* **SNR** (dB) = 10·log10(Σx² / Σ(x−y)²): signal power over embedding-noise power.
  ``None`` when nothing changed; ``0.0`` is reported for silent covers (no signal).
* **PSNR** (dB) relative to full scale (2^(bits−1) for signed samples).
* Changed / total sample values and the maximum absolute change.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any

import numpy as np
import numpy.typing as npt


@dataclass(frozen=True)
class AudioQuality:
    mse: float
    snr_db: float | None
    psnr_db: float | None
    changed_values: int
    total_values: int
    max_abs_change: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def compare_audio(cover: npt.NDArray[Any], stego: npt.NDArray[Any], bits: int) -> AudioQuality:
    if cover.shape != stego.shape:
        raise ValueError("shape mismatch")
    x = cover.astype(np.float64)
    if bits == 8:
        x = x - 128.0
    d = cover.astype(np.int64) - stego.astype(np.int64)
    noise = float(np.sum(d.astype(np.float64) ** 2))
    signal = float(np.sum(x**2))
    mse = noise / max(1, d.size)
    full_scale = float(2 ** (bits - 1))
    if noise == 0:
        snr = psnr = None
    else:
        snr = round(10 * math.log10(signal / noise), 3) if signal > 0 else 0.0
        psnr = round(10 * math.log10(full_scale**2 / mse), 3)
    return AudioQuality(
        mse=round(mse, 9),
        snr_db=snr,
        psnr_db=psnr,
        changed_values=int(np.count_nonzero(d)),
        total_values=int(d.size),
        max_abs_change=int(np.abs(d).max()) if d.size else 0,
    )
