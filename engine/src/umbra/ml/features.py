"""Hand-designed steganalysis features for images.

Three groups, each aimed at a different embedding family:

* **SPAM** (Pevný, Bas & Fridrich, "Steganalysis by subtractive pixel adjacency
  matrix", IEEE TIFS 2010), first order, T = 3: transition probabilities of
  clipped neighbour differences, averaged over the four straight and the four
  diagonal directions (2 × 49 features). Sensitive to the added noise of ±1
  matching and of LSB replacement.
* **LSB statistics** from the Phase 6 detectors: RS and SPA raw estimates,
  chi-square p, pair imbalance and smooth-pair fraction (5 features).
* **Histogram shape** (6 features): flatness of value counts inside aligned
  groups of 4 and 8 values (k-bit replacement equalises them), and the
  histogram characteristic function centre of mass (HCF-COM, Harmsen &
  Pearlman 2003) of the value and adjacency histograms, each also calibrated
  against a 2×2-averaged copy of the image (Ker 2005), for ±1 matching.
* **QIM lattice concentration**: the mean resultant length of the phase
  2π·c/(Δ/2) for the DCT (Δ = 16) and Haar (Δ = 6) coefficients that Umbra's
  QIM algorithms use, and for control coefficients that they never touch
  (4 features). These features are **targeted** at Umbra's parameters and will
  not generalise to QIM with unknown steps.

All features are computed from all colour channels (pooled).
"""

from __future__ import annotations

from typing import Any

import numpy as np
import numpy.typing as npt

from ..analysis import detectors as d
from ..image.algorithms.block_qim import HAAR2, dct_matrix

T = 3
F64 = npt.NDArray[np.float64]

_DCT8 = dct_matrix(8)
DCT_USED = ((1, 2), (2, 1), (2, 2), (3, 1))
DCT_CONTROL = ((1, 3), (3, 2), (2, 3), (1, 1))
HAAR_USED = ((0, 1), (1, 0))
HAAR_CONTROL = ((1, 1),)


def _markov(a: npt.NDArray[np.int64], b: npt.NDArray[np.int64]) -> F64:
    """P(next = b | current = a) for clipped differences in [-T, T] → 49 values."""
    k = 2 * T + 1
    idx = (a + T) * k + (b + T)
    counts = np.bincount(idx.reshape(-1), minlength=k * k).astype(np.float64).reshape(k, k)
    rows = counts.sum(axis=1, keepdims=True)
    out: F64 = np.divide(counts, rows, out=np.zeros_like(counts), where=rows > 0).reshape(-1)
    return out


def _spam(ch: npt.NDArray[np.int64]) -> F64:
    def diffs(x: npt.NDArray[np.int64]) -> npt.NDArray[np.int64]:
        return np.clip(x[:, :-1] - x[:, 1:], -T, T)

    straight = []
    for x in (ch, ch[:, ::-1], ch.T, ch.T[:, ::-1]):  # →, ←, ↓, ↑
        dx = diffs(x)
        straight.append(_markov(dx[:, :-1], dx[:, 1:]))
    diag = []
    for x in (ch, ch[:, ::-1], ch[::-1, :], ch[::-1, ::-1]):  # ↘ ↙ ↗ ↖
        dd = np.clip(x[:-1, :-1] - x[1:, 1:], -T, T)
        diag.append(_markov(dd[:-1, :-1], dd[1:, 1:]))
    return np.concatenate([np.mean(straight, axis=0), np.mean(diag, axis=0)])


def _block_coefs(ch: F64, basis: F64) -> F64:
    b = basis.shape[0]
    h, w = ch.shape[0] // b * b, ch.shape[1] // b * b
    blocks = ch[:h, :w].reshape(h // b, b, w // b, b).transpose(0, 2, 1, 3)
    out: F64 = basis @ blocks @ basis.T
    return out


def _resultant(c: F64, delta: float) -> float:
    """Mean resultant length of the phase on the Δ/2 lattice, over coefficients with |c| ≥ Δ."""
    c = c[np.abs(c) >= delta]  # near-zero coefficients sit on every lattice; ignore them
    if c.size < 16:
        return 0.0
    ph = 2 * np.pi * c / (delta / 2)
    return float(np.hypot(np.cos(ph).mean(), np.sin(ph).mean()))


def _lattice(px: npt.NDArray[Any]) -> list[float]:
    used_d, ctl_d, used_h, ctl_h = [], [], [], []
    for c in range(px.shape[2]):
        ch = px[:, :, c].astype(np.float64)
        dc = _block_coefs(ch, _DCT8)
        used_d += [dc[:, :, i, j].reshape(-1) for i, j in DCT_USED]
        ctl_d += [dc[:, :, i, j].reshape(-1) for i, j in DCT_CONTROL]
        hc = _block_coefs(ch, HAAR2)
        used_h += [hc[:, :, i, j].reshape(-1) for i, j in HAAR_USED]
        ctl_h += [hc[:, :, i, j].reshape(-1) for i, j in HAAR_CONTROL]
    cat = np.concatenate
    return [_resultant(cat(used_d), 16.0), _resultant(cat(ctl_d), 16.0),
            _resultant(cat(used_h), 6.0), _resultant(cat(ctl_h), 6.0)]


def _lsb(px: npt.NDArray[Any]) -> list[float]:
    rows = px.transpose(2, 0, 1).reshape(-1, px.shape[1])
    rs = d.rs_analysis(rows)
    spa = d.sample_pair_analysis(rows)
    chi = d.chi_square_attack(rows, steps=1)
    return [rs.raw if rs.raw is not None else 0.0, spa.raw if spa.raw is not None else 0.0,
            chi.p_value, d.pair_imbalance(rows), d.smooth_fraction(rows)]


def _group_flatness(flat: npt.NDArray[np.int64], g: int) -> float:
    """Mean coefficient of variation of counts inside aligned groups of ``g`` values."""
    h = np.bincount(flat, minlength=256)[:256].astype(np.float64).reshape(-1, g)
    tot = h.sum(axis=1)
    keep = tot >= 8 * g
    if not keep.any():
        return 0.0
    hk = h[keep]
    return float(np.mean(hk.std(axis=1) / hk.mean(axis=1)))


def _hcf_com(h: F64) -> float:
    spec = np.abs(np.fft.rfft(h))[1:]
    if spec.sum() <= 0:
        return 0.0
    k = np.arange(1, spec.size + 1)
    return float((k * spec).sum() / spec.sum() / spec.size)


def _adjacency_com(ch: npt.NDArray[np.int64]) -> float:
    h2 = np.bincount((ch[:, :-1] * 256 + ch[:, 1:]).reshape(-1), minlength=65536)
    spec = np.abs(np.fft.rfft2(h2.reshape(256, 256).astype(np.float64)))
    spec[0, 0] = 0.0
    if spec.sum() <= 0:
        return 0.0
    ky = np.minimum(np.arange(256), 256 - np.arange(256))[:, None]
    kx = np.arange(spec.shape[1])[None, :]
    return float(((ky + kx) * spec).sum() / spec.sum() / 256)


def _histogram_shape(px: npt.NDArray[Any]) -> list[float]:
    flat = px.reshape(-1).astype(np.int64)
    h = np.bincount(flat, minlength=256)[:256].astype(np.float64)
    h0 = px.shape[0] // 2 * 2
    w0 = px.shape[1] // 2 * 2
    small = px[:h0, :w0].astype(np.float64).reshape(h0 // 2, 2, w0 // 2, 2, -1).mean(axis=(1, 3))
    hs = np.bincount(np.rint(small).astype(np.int64).reshape(-1), minlength=256)[:256]
    com, com_s = _hcf_com(h), _hcf_com(hs.astype(np.float64))
    adj = np.mean([_adjacency_com(px[:, :, c].astype(np.int64)) for c in range(px.shape[2])])
    adj_s = np.mean([_adjacency_com(np.rint(small[:, :, c]).astype(np.int64))
                     for c in range(small.shape[2])])
    return [_group_flatness(flat, 4), _group_flatness(flat, 8), com,
            com / com_s if com_s > 0 else 1.0, float(adj), float(adj / adj_s) if adj_s > 0 else 1.0]


def feature_names() -> list[str]:
    k = 2 * T + 1
    pairs = [f"{a - T}>{b - T}" for a in range(k) for b in range(k)]
    return ([f"spam_s[{p}]" for p in pairs] + [f"spam_d[{p}]" for p in pairs]
            + ["rs_raw", "spa_raw", "chi_p", "pair_imbalance", "smooth_fraction"]
            + ["flat4", "flat8", "hcf_com", "hcf_com_calibrated", "adj_hcf_com",
               "adj_hcf_com_calibrated"]
            + ["qim_dct_used", "qim_dct_control", "qim_haar_used", "qim_haar_control"])


def feature_groups() -> dict[str, slice]:
    return {"SPAM residual transitions": slice(0, 98), "LSB statistics": slice(98, 103),
            "Histogram shape": slice(103, 109), "QIM lattice": slice(109, 113)}


def extract(px: npt.NDArray[Any]) -> F64:
    """Feature vector (113 values) for an 8-bit image array of shape (H, W, C)."""
    if px.dtype != np.uint8 or px.ndim != 3:
        raise ValueError("expected uint8 (H, W, C)")
    spam = np.mean([_spam(px[:, :, c].astype(np.int64)) for c in range(px.shape[2])], axis=0)
    out: F64 = np.concatenate([spam, _lsb(px), _histogram_shape(px), _lattice(px)])
    return out.astype(np.float64)
