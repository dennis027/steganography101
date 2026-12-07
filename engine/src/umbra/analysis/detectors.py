"""Statistical LSB steganalysis detectors.

All detectors take a 2-D integer array of *sequences*: image channel rows, or
audio channels. Adjacent values along the last axis are treated as neighbours.
Each detector returns a plain dataclass with its statistic and the evidence it
saw, so results can be explained rather than only scored.

References
* Westfeld & Pfitzmann, "Attacks on Steganographic Systems", IH 1999 (chi-square attack).
* Fridrich, Goljan & Du, "Reliable detection of LSB steganography in color and
  grayscale images", ACM MM&Sec 2001 (RS analysis).
* Dumitrescu, Wu & Wang, "Detection of LSB steganography via sample pair
  analysis", IEEE TSP 51(7), 2003 (SPA).

These detectors target LSB **replacement**. They are largely blind to ±1
matching and to transform-domain (DCT/DWT QIM) embedding, and that is reported, not hidden.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Any

import numpy as np
import numpy.typing as npt
from scipy.stats import chi2 as chi2_dist

Seq = npt.NDArray[Any]
MIN_EXPECTED = 5.0
# Applicability gates (see docs/algorithms/steganalysis.md):
MIN_SMOOTH_FRACTION = 0.02  # RS/SPA need neighbours that often share an LSB pair class
MIN_MEAN_PAIR_COUNT = 50.0  # chi-square needs well-populated histogram pairs


# ----------------------------------------------------------------------------- chi-square
@dataclass(frozen=True)
class ChiSquareResult:
    statistic: float
    dof: int
    p_value: float  # probability that pair counts are this equal by chance; ≈1 ⇒ LSB-replaced
    curve: list[tuple[float, float]] = field(default_factory=list)  # (fraction analysed, p)
    sequential_fraction: float = 0.0  # longest prefix with p > 0.95
    applicable: bool = True  # histogram pairs populated enough for the test to mean anything

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _chi_square(values: npt.NDArray[np.int64], offset: int) -> tuple[float, int, float]:
    h = np.bincount(values - offset)
    if h.size % 2:
        h = np.append(h, 0)
    even, odd = h[0::2].astype(np.float64), h[1::2].astype(np.float64)
    expected = (even + odd) / 2
    keep = expected >= MIN_EXPECTED
    if keep.sum() < 2:
        return 0.0, 0, 0.0
    stat = float(np.sum((even[keep] - expected[keep]) ** 2 / expected[keep]))
    dof = int(keep.sum() - 1)
    return stat, dof, float(chi2_dist.sf(stat, dof))


def chi_square_attack(seq: Seq, steps: int = 50) -> ChiSquareResult:
    """Whole-carrier test plus the sequential curve over growing prefixes (raster order)."""
    flat = seq.reshape(-1).astype(np.int64)
    offset = int(flat.min()) if flat.size else 0
    offset -= offset & 1  # keep pairs aligned on (2k, 2k+1)
    stat, dof, p = _chi_square(flat, offset)
    applicable = dof > 0 and flat.size / (dof + 1) >= MIN_MEAN_PAIR_COUNT
    curve: list[tuple[float, float]] = []
    for i in range(1, steps + 1):
        frac = i / steps
        n = int(flat.size * frac)
        if n < 64:
            continue
        _, _, pi = _chi_square(flat[:n], offset)
        curve.append((round(frac, 4), round(pi, 6)))
    # Longest prefix that looks equalised: ends on p > 0.95 with ≥ 90 % of its points above
    # 0.95 (tolerates single dips from small early prefixes).
    seq_frac = 0.0
    hits = 0
    for i, (frac, pi) in enumerate(curve, 1):
        hits += pi > 0.95
        if pi > 0.95 and hits >= 0.9 * i:
            seq_frac = frac
    return ChiSquareResult(round(stat, 4), dof, round(p, 6), curve, seq_frac, applicable)


# ----------------------------------------------------------------------------- RS analysis
@dataclass(frozen=True)
class RSResult:
    rate: float | None  # estimated embedding rate (bits per value), clipped to [0, 1]
    raw: float | None
    rm: float
    sm: float
    r_neg_m: float
    s_neg_m: float
    groups: int
    saturated: bool = False  # R_M ≈ S_M while R_-M ≫ S_-M: the full-embedding signature

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


_MASK = np.array([0, 1, 1, 0], dtype=bool)


def _flip_pos(x: npt.NDArray[np.int64]) -> npt.NDArray[np.int64]:
    return x ^ 1  # F1: 2k ↔ 2k+1


def _flip_neg(x: npt.NDArray[np.int64]) -> npt.NDArray[np.int64]:
    return ((x + 1) ^ 1) - 1  # F-1: 2k-1 ↔ 2k


def _smoothness(g: npt.NDArray[np.int64]) -> npt.NDArray[np.int64]:
    return np.abs(np.diff(g, axis=-1)).sum(axis=-1)  # type: ignore[no-any-return]


def _rs_counts(groups: npt.NDArray[np.int64]) -> tuple[float, float, float, float]:
    f0 = _smoothness(groups)
    pos = groups.copy()
    pos[:, _MASK] = _flip_pos(pos[:, _MASK])
    neg = groups.copy()
    neg[:, _MASK] = _flip_neg(neg[:, _MASK])
    fp, fn = _smoothness(pos), _smoothness(neg)
    n = max(1, groups.shape[0])
    return (float((fp > f0).sum()) / n, float((fp < f0).sum()) / n,
            float((fn > f0).sum()) / n, float((fn < f0).sum()) / n)


def _rs_rate(x: float) -> float | None:
    return None if abs(x - 0.5) < 1e-12 else x / (x - 0.5)


def rs_analysis(seq: Seq) -> RSResult:
    x = seq.astype(np.int64)
    usable = x.shape[-1] // 4 * 4
    groups = x[..., :usable].reshape(-1, 4)
    if groups.shape[0] < 16:
        return RSResult(None, None, 0, 0, 0, 0, int(groups.shape[0]))
    rm, sm, rnm, snm = _rs_counts(groups)
    r1, s1, rn1, sn1 = _rs_counts(_flip_pos(groups))  # all LSBs flipped
    d0, d1 = rm - sm, r1 - s1
    dn0, dn1 = rnm - snm, rn1 - sn1
    a = 2 * (d1 + d0)
    b = dn0 - dn1 - d1 - 3 * d0
    c = d0 - dn0
    raw: float | None
    if abs(a) < 1e-12:
        raw = None if abs(b) < 1e-12 else -c / b
    else:
        # A slightly negative discriminant happens near full embedding; use the vertex then.
        disc = max(0.0, b * b - 4 * a * c)
        roots = [(-b + math.sqrt(disc)) / (2 * a), (-b - math.sqrt(disc)) / (2 * a)]
        raw = min(roots, key=abs)
        # The smaller root is correct except near full embedding, where it implies an
        # impossible negative rate and the other root is the right one.
        first = _rs_rate(raw)
        if first is not None and first < -0.1:
            other = max(roots, key=abs)
            alt = _rs_rate(other)
            if alt is not None and -0.1 <= alt <= 1.2:
                raw = other
    rate: float | None = None
    p = _rs_rate(raw) if raw is not None else None
    saturated = False
    if (p is None or p < -0.1) and abs(d0) < 0.01 and dn0 > 0.05:
        # Near 100 % the quadratic degenerates; the R/S pattern itself is unambiguous.
        p, saturated = 1.0, True
    elif p is not None and p < -0.1:
        p = None
    if p is not None:
        rate = float(min(1.0, max(0.0, p)))
        raw = float(p)
    return RSResult(None if rate is None else round(rate, 4),
                    None if p is None else round(p, 4),
                    round(rm, 5), round(sm, 5), round(rnm, 5), round(snm, 5), int(groups.shape[0]),
                    saturated)


# ----------------------------------------------------------------------------- SPA
@dataclass(frozen=True)
class SPAResult:
    rate: float | None  # estimated embedding rate (bits per value), clipped to [0, 1]
    raw: float | None
    pairs: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def sample_pair_analysis(seq: Seq) -> SPAResult:
    x = seq.astype(np.int64)
    u, v = x[..., :-1].reshape(-1), x[..., 1:].reshape(-1)
    n = int(u.size)
    if n < 64:
        return SPAResult(None, None, n)
    v_even = (v & 1) == 0
    xs = int(np.count_nonzero((v_even & (u < v)) | (~v_even & (u > v))))
    ys = int(np.count_nonzero((v_even & (u > v)) | (~v_even & (u < v))))
    gamma = int(np.count_nonzero((u >> 1) == (v >> 1)))
    if gamma == 0:
        return SPAResult(None, None, n)
    a, b, c = 2.0 * gamma, 2.0 * (2 * xs - n), float(ys - xs)
    disc = max(0.0, b * b - 4 * a * c)  # vertex when no real root (near full embedding)
    roots = [(-b + math.sqrt(disc)) / (2 * a), (-b - math.sqrt(disc)) / (2 * a)]
    beta = min(roots)
    p = 2 * beta
    return SPAResult(round(float(min(1.0, max(0.0, p))), 4), round(float(p), 4), n)


def smooth_fraction(seq: Seq) -> float:
    """Fraction of neighbouring pairs in the same LSB pair class (⌊u/2⌋ = ⌊v/2⌋).

    RS and SPA draw all their information from such pairs; below
    ``MIN_SMOOTH_FRACTION`` (e.g. loud 16-bit audio) their estimates are noise.
    """
    x = seq.astype(np.int64)
    u, v = x[..., :-1].reshape(-1), x[..., 1:].reshape(-1)
    return round(float(np.mean((u >> 1) == (v >> 1))), 5) if u.size else 0.0


# ----------------------------------------------------------------------------- descriptive
def histogram(seq: Seq, bins: int) -> list[int]:
    flat = seq.reshape(-1).astype(np.int64)
    lo = int(flat.min()) if flat.size else 0
    out: list[int] = np.bincount(flat - lo, minlength=bins)[:bins].astype(int).tolist()
    return out


def pair_imbalance(seq: Seq) -> float:
    """Mean |h(2k) − h(2k+1)| / (h(2k)+h(2k+1)) over populated pairs; LSB replacement → 0."""
    flat = seq.reshape(-1).astype(np.int64)
    if not flat.size:
        return 0.0
    lo = int(flat.min())
    lo -= lo & 1
    h = np.bincount(flat - lo).astype(np.float64)
    if h.size % 2:
        h = np.append(h, 0)
    e, o = h[0::2], h[1::2]
    keep = (e + o) >= 2 * MIN_EXPECTED
    if not keep.any():
        return 0.0
    return round(float(np.mean(np.abs(e[keep] - o[keep]) / (e[keep] + o[keep]))), 5)


def lsb_ones_fraction(seq: Seq) -> float:
    flat = seq.reshape(-1)
    return round(float(np.mean(flat & 1)), 5) if flat.size else 0.0
