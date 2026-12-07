"""Steganalysis of a loaded image or WAV file, with an explained, graded verdict.

Verdict levels: ``NO_EVIDENCE`` < ``WEAK`` < ``MODERATE`` < ``STRONG``, plus
``INCONCLUSIVE`` when no detector is applicable to the data. They express how
strongly the *measured indicators* point to LSB-replacement embedding. They are never
proof: false positives occur (unusual histograms, prior processing) and some methods
(±1 matching, transform-domain QIM, very low rates) are not detected at all.

Rules (calibrated on synthetic covers, see docs/algorithms/steganalysis.md):
* RS and SPA each estimate the embedding rate. On clean calibration covers both
  stayed within ±0.05.
  - both ≥ 0.25            → STRONG
  - both ≥ 0.10            → MODERATE
  - either ≥ 0.10, or both ≥ 0.06 → WEAK
* Chi-square p > 0.99 over the whole carrier (pairs fully equalised) raises the level by one.
* A valid Umbra marked header is a format signature: STRONG, reported as such.
* Applicability: RS/SPA count only if ≥ 2 % of neighbouring values share an LSB pair class;
  chi-square only if histogram pairs hold ≥ 50 values on average. If nothing applies
  and no signature is found, the verdict is INCONCLUSIVE, never NO_EVIDENCE.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np

from ..audio.io import LoadedAudio
from ..core import container as c
from ..core.errors import HeaderCorrupt, NoPayloadFound, UnsupportedVersion
from ..core.registry import get_algorithm_by_code
from ..image.io import LoadedImage
from . import detectors as d

LEVELS = ["NO_EVIDENCE", "WEAK", "MODERATE", "STRONG"]
VERDICTS = [*LEVELS, "INCONCLUSIVE"]
LIMITATIONS = [
    "Statistical indicators, not proof: unusual or previously processed media can trigger them.",
    "LSB matching (±1), transform-domain (DCT/DWT) embedding and very low payloads (< ~5 %) are "
    "generally not detected by these tests.",
    "Rate estimates have a typical error of about ±0.05 on the calibration set.",
]


@dataclass
class ChannelResult:
    channel: str
    chi_square: d.ChiSquareResult
    rs: d.RSResult
    spa: d.SPAResult
    pair_imbalance: float
    lsb_ones: float
    histogram: list[int]
    smooth_fraction: float = 0.0
    histogram_start: int = 0  # sample value of histogram[0]

    @property
    def rates_applicable(self) -> bool:
        return self.smooth_fraction >= d.MIN_SMOOTH_FRACTION

    def to_dict(self) -> dict[str, Any]:
        return {"channel": self.channel, "chi_square": self.chi_square.to_dict(),
                "smooth_fraction": self.smooth_fraction,
                "rates_applicable": self.rates_applicable,
                "rs": self.rs.to_dict(), "spa": self.spa.to_dict(),
                "pair_imbalance": self.pair_imbalance, "lsb_ones": self.lsb_ones,
                "histogram": self.histogram, "histogram_start": self.histogram_start}


@dataclass
class AnalysisReport:
    media: str
    verdict: str
    estimated_rate: float | None
    reasons: list[str]
    signature: dict[str, Any] | None
    overall: ChannelResult
    channels: list[ChannelResult]
    properties: dict[str, Any]
    limitations: list[str] = field(default_factory=lambda: list(LIMITATIONS))
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"media": self.media, "verdict": self.verdict,
                "estimated_rate": self.estimated_rate, "reasons": self.reasons,
                "signature": self.signature, "overall": self.overall.to_dict(),
                "channels": [ch.to_dict() for ch in self.channels],
                "properties": self.properties, "limitations": self.limitations,
                "warnings": self.warnings}


def _channel(name: str, seq: Any, bins: int) -> ChannelResult:
    return ChannelResult(name, d.chi_square_attack(seq), d.rs_analysis(seq),
                         d.sample_pair_analysis(seq), d.pair_imbalance(seq),
                         d.lsb_ones_fraction(seq), d.histogram(seq, bins), d.smooth_fraction(seq),
                         int(seq.min()) if seq.size else 0)


def _signature(carrier: Any, media: str) -> dict[str, Any] | None:
    """Look for an Umbra marked header in the public prefix of every algorithm of this media."""
    from ..core.bits import bits_to_bytes
    from ..core.registry import list_algorithms

    for algo in list_algorithms(media):
        if algo.capacity_bits(carrier) < c.FIXED_HEADER_LEN * 8:
            continue
        try:
            raw = bits_to_bytes(algo.extract_bits(carrier, c.FIXED_HEADER_LEN * 8))
            header, _ = c.parse_fixed_header(raw)
        except (NoPayloadFound, HeaderCorrupt, UnsupportedVersion):
            continue
        if header.algo_code == algo.code:
            found = get_algorithm_by_code(header.algo_code)
            return {"format": "Umbra marked container", "version": header.version,
                    "algorithm": found.id if found else header.algo_code,
                    "encrypted": header.encrypted, "body_bytes": header.body_len}
    return None


def verdict_from(rs: float | None, spa: float | None, chi_p: float,
                 signature: dict[str, Any] | None, *, rates_applicable: bool = True,
                 chi_applicable: bool = True) -> tuple[str, list[str]]:
    reasons: list[str] = []
    level = 0
    if not rates_applicable:
        rs = spa = None
        reasons.append("RS and SPA are not applicable: neighbouring values rarely share an LSB "
                       "pair class (typical of loud, high-resolution audio), so their estimates "
                       "were ignored.")
    if not chi_applicable:
        chi_p = 0.0
        reasons.append("Chi-square is not applicable: the value histogram is too sparse.")
    r, s = rs or 0.0, spa or 0.0
    if r >= 0.25 and s >= 0.25:
        level = 3
        reasons.append(f"RS ({r:.2f}) and SPA ({s:.2f}) both estimate a high embedding rate.")
    elif r >= 0.10 and s >= 0.10:
        level = 2
        reasons.append(f"RS ({r:.2f}) and SPA ({s:.2f}) agree on a moderate embedding rate.")
    elif r >= 0.10 or s >= 0.10 or (r >= 0.06 and s >= 0.06):
        level = 1
        reasons.append(f"Rate estimates are above the clean-cover range (RS {r:.2f}, SPA {s:.2f}) "
                       "but do not agree strongly.")
    if chi_p > 0.99:
        if level < 3:
            level += 1
        reasons.append(f"Chi-square: histogram pairs are equalised across the whole carrier "
                       f"(p = {chi_p:.3f}), the classic LSB-replacement signature.")
    if signature is not None:
        level = 3
        reasons.insert(0, f"A valid Umbra container header was found ({signature['algorithm']}).")
    if level == 0 and not rates_applicable and not chi_applicable:
        reasons.append("No applicable detector: the result is inconclusive.")
        return "INCONCLUSIVE", reasons
    if level == 0:
        reasons.append("No indicator exceeded its threshold. This is not evidence that the file is "
                       "clean (see limitations).")
    return LEVELS[level], reasons


def _finish(media: str, carrier: Any, chans: list[ChannelResult], overall: ChannelResult,
            props: dict[str, Any], warnings: list[str]) -> AnalysisReport:
    sig = _signature(carrier, media)
    level, reasons = verdict_from(overall.rs.rate, overall.spa.rate, overall.chi_square.p_value,
                                  sig, rates_applicable=overall.rates_applicable,
                                  chi_applicable=overall.chi_square.applicable)
    rates = [x for x in (overall.rs.rate, overall.spa.rate) if x is not None]
    est = (round(float(np.mean(rates)), 3)
           if rates and overall.rates_applicable and level in {"WEAK", "MODERATE", "STRONG"}
           else None)
    return AnalysisReport(media, level, est, reasons, sig, overall, chans, props,
                          warnings=warnings)


def analyze_image(img: LoadedImage) -> AnalysisReport:
    px = img.pixels
    rows = px.transpose(2, 0, 1)  # (C, H, W): each row is a sequence
    chans = [_channel(name, rows[i], 256) for i, name in enumerate(img.channel_names)]
    overall = _channel("all", rows.reshape(-1, px.shape[1]), 256)
    warnings = list(img.warnings)
    if img.format in {"JPEG", "WEBP"}:
        warnings.append("Lossy format: pixel-LSB statistics of a decoded JPEG/WebP are not "
                        "meaningful for LSB steganalysis; results are unreliable.")
    props = {"width": img.width, "height": img.height, "channels": img.channel_names,
             "format": img.format}
    return _finish("image", px, chans, overall, props, warnings)


def analyze_audio(audio: LoadedAudio) -> AnalysisReport:
    s = audio.samples
    seqs = s.T  # (channels, frames)
    bins = 256 if audio.bits_per_sample == 8 else 512  # histogram view: lowest 512 values
    chans = [_channel(name, seqs[i:i + 1], bins) for i, name in enumerate(audio.channel_names)]
    overall = _channel("all", seqs, bins)
    for ch in [overall, *chans]:  # centre the histogram view on the busiest region
        ch.histogram_start, ch.histogram = _centred_histogram(
            seqs if ch is overall else seqs[audio.channel_names.index(ch.channel)], bins)
    props = {"frames": audio.frames, "channels": audio.channel_names,
             "sample_rate": audio.sample_rate, "bits_per_sample": audio.bits_per_sample,
             "duration_s": round(audio.duration_s, 3)}
    warnings = list(audio.warnings)
    if np.count_nonzero(s) < s.size * 0.5:
        warnings.append("More than half of the samples are zero (silence); "
                        "estimates are unreliable.")
    return _finish("audio", s, chans, overall, props, warnings)


def _centred_histogram(seq: Any, bins: int) -> tuple[int, list[int]]:
    """``bins`` values around the median; samples outside the window are not counted."""
    flat = seq.reshape(-1).astype(np.int64)
    centre = int(np.median(flat)) if flat.size else 0
    lo = centre - bins // 2
    lo -= lo & 1
    rel = flat - lo
    h = np.bincount(rel[(rel >= 0) & (rel < bins)], minlength=bins)[:bins]
    out: list[int] = h.astype(int).tolist()
    return lo, out


def analyze(media_obj: LoadedImage | LoadedAudio) -> AnalysisReport:
    if isinstance(media_obj, LoadedAudio):
        return analyze_audio(media_obj)
    return analyze_image(media_obj)


def lsb_plane(img: LoadedImage) -> Any:
    """LSB plane for display: per-pixel parity of the channel sum (0/255), shape (H, W)."""
    bits = (img.pixels & 1).sum(axis=2) & 1 if img.pixels.shape[2] > 1 else img.pixels[..., 0] & 1
    return (bits * 255).astype(np.uint8)
