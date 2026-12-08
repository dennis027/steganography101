"""Audio spectrogram and level statistics for WAV files.

Spectrograms reveal content placed in the frequency domain: images drawn into the spectrum,
tones or carriers above normal hearing, and abrupt edits. The image is a short-time Fourier
transform (Hann window) of the mixed-down signal, with low frequencies at the bottom.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import numpy.typing as npt

from ..audio.io import DEFAULT_MAX_FRAMES, load_wav
from ..core.errors import InvalidParameter
from ..image.io import array_to_png

FFT_SIZES = (256, 512, 1024, 2048)
MAX_COLUMNS = 1600
MAX_WINDOWS_PER_COLUMN = 8
DYNAMIC_RANGE_DB = 90.0
# Perceptually ordered dark-to-bright ramp (black, indigo, magenta, orange, pale yellow).
_RAMP = np.array([[0, 0, 4], [40, 11, 84], [101, 21, 110], [159, 42, 99], [212, 72, 66],
                  [245, 125, 21], [250, 193, 39], [252, 255, 164]], dtype=np.float64)


def _colormap(v: npt.NDArray[Any]) -> npt.NDArray[Any]:
    """Map values in [0, 1] to RGB through the ramp."""
    x = np.clip(v, 0.0, 1.0) * (len(_RAMP) - 1)
    lo = np.floor(x).astype(int)
    hi = np.minimum(lo + 1, len(_RAMP) - 1)
    t = (x - lo)[..., None]
    out: npt.NDArray[Any] = (_RAMP[lo] * (1 - t) + _RAMP[hi] * t).astype(np.uint8)
    return out


def _mono(samples: npt.NDArray[Any], bits: int) -> npt.NDArray[Any]:
    x = samples.astype(np.float64)
    x = (x - 128.0) / 128.0 if samples.dtype == np.uint8 else x / float(2 ** (bits - 1))
    return np.asarray(x.mean(axis=1))


def _dbfs(v: float) -> float | None:
    return round(float(20 * np.log10(v)), 2) if v > 0 else None


def spectrogram(data: bytes, fft_size: int = 1024,
                max_frames: int = DEFAULT_MAX_FRAMES) -> dict[str, Any]:
    if fft_size not in FFT_SIZES:
        raise InvalidParameter("fft_size must be 256, 512, 1024 or 2048")
    audio = load_wav(data, max_frames=max_frames)
    x = _mono(audio.samples, audio.bits_per_sample)
    n = len(x)
    if n < fft_size:
        raise InvalidParameter("The recording is shorter than one analysis window")

    starts_all = n - fft_size + 1
    columns = min(MAX_COLUMNS, max(1, starts_all // (fft_size // 4)))
    edges = np.linspace(0, starts_all, columns + 1).astype(int)
    window = np.hanning(fft_size)
    power = np.empty((fft_size // 2 + 1, columns))
    analysed = 0
    for c in range(columns):
        lo, hi = edges[c], max(edges[c + 1], edges[c] + 1)
        k = min(MAX_WINDOWS_PER_COLUMN, max(1, (hi - lo) // (fft_size // 2) + 1))
        offs = np.linspace(lo, hi - 1, k).astype(int)
        frames = np.stack([x[o:o + fft_size] for o in offs]) * window
        spec = np.abs(np.fft.rfft(frames, axis=1)) ** 2
        power[:, c] = spec.mean(axis=0)
        analysed += k * fft_size
    db = 10.0 * np.log10(power + 1e-20)
    top = float(db.max())
    norm = (db - (top - DYNAMIC_RANGE_DB)) / DYNAMIC_RANGE_DB
    img = _colormap(np.flipud(norm))

    freqs = np.fft.rfftfreq(fft_size, 1.0 / audio.sample_rate)
    total = float(power.sum()) or 1.0
    nyq = audio.sample_rate / 2
    bands: list[dict[str, Any]] = []
    spans: list[tuple[float, float, str]] = [
        (0, 300, "Low (below 300 Hz)"), (300, 4000, "Speech (300 Hz-4 kHz)"),
        (4000, 16000, "High (4-16 kHz)"), (16000, nyq + 1, "Near-ultrasonic (above 16 kHz)")]
    for lo_hz, hi_hz, label in spans:
        if lo_hz >= nyq:
            continue
        sel = (freqs >= lo_hz) & (freqs < hi_hz)
        bands.append({"label": label, "from_hz": lo_hz, "to_hz": min(hi_hz, nyq),
                      "share": round(float(power[sel].sum()) / total, 5)})

    peak = float(np.abs(x).max())
    rms = float(np.sqrt(np.mean(x ** 2)))
    notes = []
    near_us = next((b for b in bands if b["from_hz"] == 16000), None)
    if near_us and near_us["share"] > 0.05:
        notes.append("More than 5 % of the energy is above 16 kHz, which most people cannot hear. "
                     "Look for tones, carriers or patterns there.")
    if peak >= 0.999:
        notes.append("The signal reaches full scale: it is clipped in places.")
    return {
        "image": array_to_png(np.ascontiguousarray(img)), "width": columns,
        "height": fft_size // 2 + 1, "fft_size": fft_size, "sample_rate": audio.sample_rate,
        "channels": audio.channels, "bits_per_sample": audio.bits_per_sample,
        "duration_s": round(audio.duration_s, 3), "frames": n,
        "max_frequency_hz": nyq, "coverage": round(min(1.0, analysed / n), 3),
        "peak_dbfs": _dbfs(peak), "rms_dbfs": _dbfs(rms),
        "dc_offset": round(float(x.mean()), 6), "bands": bands,
        "warnings": list(audio.warnings), "notes": notes,
    }
