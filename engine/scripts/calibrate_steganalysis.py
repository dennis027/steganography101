"""Reproduce the steganalysis calibration table in docs/algorithms/steganalysis.md.

Synthetic photo-like covers (smoothed noise + gradient + sensor noise, 256²) are
embedded at fixed rates with each algorithm; we report mean ± sd of the RS and SPA
estimates and how often each verdict was reached. Usage:

    python scripts/calibrate_steganalysis.py [--seeds 8]
"""

from __future__ import annotations

import argparse
from collections import Counter

import numpy as np
from scipy.ndimage import gaussian_filter

from umbra.analysis.report import analyze, verdict_from
from umbra.core.registry import get_algorithm
from umbra.image.io import LoadedImage

KEY = b"k" * 32


def photo_like(seed: int, n: int = 256) -> np.ndarray:
    r = np.random.default_rng(seed)
    b = gaussian_filter(r.normal(0, 1, (n, n, 3)), (2, 2, 0))
    b = (b - b.min()) / np.ptp(b)
    g = np.linspace(0, 1, n)[None, :, None]
    return np.clip((0.7 * b + 0.3 * g) * 255 + r.normal(0, 2, b.shape), 0, 255).astype(np.uint8)


def embed(px: np.ndarray, algo_id: str, rate: float, seed: int) -> np.ndarray:
    if rate == 0:
        return px
    algo = get_algorithm(algo_id)
    n = int(algo.capacity_bits(px) * rate)
    bits = np.random.default_rng(1000 + seed).integers(0, 2, n, dtype=np.uint8)
    return algo.embed_bits(px, bits, KEY)  # type: ignore[no-any-return]


CASES = [("clean cover", "image.lsb.random.v1", 0.0)] + [
    ("LSB replacement (keyed)", "image.lsb.random.v1", r) for r in (0.05, 0.1, 0.2, 0.5, 1.0)
] + [
    ("LSB matching ±1", "image.lsb.matching.v1", 1.0),
    ("Edge-adaptive LSB", "image.lsb.adaptive.v1", 1.0),
    ("DCT QIM", "image.dct.qim.v1", 1.0),
    ("DWT Haar QIM", "image.dwt.haar.qim.v1", 1.0),
]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=8)
    args = ap.parse_args()
    print("| Method | Rate (of capacity) | RS mean ± sd | SPA mean ± sd | Verdicts |")
    print("|---|---|---|---|---|")
    for name, algo, rate in CASES:
        rs, spa, verdicts = [], [], Counter()
        for s in range(args.seeds):
            px = embed(photo_like(s), algo, rate, s)
            rep = analyze(LoadedImage(px, None, "PNG", "RGB"))
            o = rep.overall
            rs.append(o.rs.raw if o.rs.raw is not None else np.nan)
            spa.append(o.spa.raw if o.spa.raw is not None else np.nan)
            v, _ = verdict_from(o.rs.rate, o.spa.rate, o.chi_square.p_value, None,
                                rates_applicable=o.rates_applicable,
                                chi_applicable=o.chi_square.applicable)
            verdicts[v] += 1
        vtxt = ", ".join(f"{k.replace('_', ' ').lower()} {n}" for k, n in verdicts.most_common())
        print(f"| {name} | {rate:.0%} | {np.nanmean(rs):+.3f} ± {np.nanstd(rs):.3f} "
              f"| {np.nanmean(spa):+.3f} ± {np.nanstd(spa):.3f} | {vtxt} |")


if __name__ == "__main__":
    main()
