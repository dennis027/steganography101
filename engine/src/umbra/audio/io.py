"""Strict WAV (RIFF/WAVE, integer PCM) reading and writing.

A small, explicit parser is used instead of a general audio library so that
every length read from the file is bounds-checked before use (threat model #12):

* Only ``RIFF``/``WAVE`` is accepted (RF64, AIFF, compressed and float formats are rejected).
* ``fmt `` must precede ``data``; chunk sizes may not run past the end of the file.
* Format tag 1 (PCM), or 0xFFFE (EXTENSIBLE) with the PCM sub-format GUID.
* 8-bit (unsigned), 16-, 24- or 32-bit (signed, little-endian) samples.
* Channels ≤ 8, sample rate 1 Hz – 768 kHz, frame count ≤ ``max_frames`` (checked
  **before** samples are decoded).

Samples are returned as an array of shape (frames, channels): ``uint8`` for
8-bit, ``int16`` for 16-bit and ``int32`` for 24/32-bit (24-bit values are
sign-extended). Writing produces a canonical file with only ``fmt `` and
``data``; other chunks (LIST, cue, bext…) are not copied, with a warning.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import numpy.typing as npt

from ..core.errors import ResourceLimitExceeded, UnsupportedMedia

DEFAULT_MAX_FRAMES = 48_000 * 60 * 30  # 30 minutes at 48 kHz
MAX_CHANNELS = 8
MAX_SAMPLE_RATE = 768_000
FORMAT_PCM = 0x0001
FORMAT_EXTENSIBLE = 0xFFFE
_PCM_GUID_TAIL = bytes.fromhex("000000001000800000aa00389b71")  # KSDATAFORMAT_SUBTYPE_PCM after tag

Samples = npt.NDArray[Any]


@dataclass
class LoadedAudio:
    samples: Samples  # (frames, channels)
    sample_rate: int
    bits_per_sample: int
    warnings: list[str] = field(default_factory=list)
    format: str = "WAV"
    media: str = "audio"

    @property
    def frames(self) -> int:
        return int(self.samples.shape[0])

    @property
    def channels(self) -> int:
        return int(self.samples.shape[1])

    @property
    def duration_s(self) -> float:
        return self.frames / self.sample_rate if self.sample_rate else 0.0

    @property
    def channel_names(self) -> list[str]:
        if self.channels == 1:
            return ["M"]
        if self.channels == 2:
            return ["L", "R"]
        return [f"ch{i + 1}" for i in range(self.channels)]

    # -- media-neutral carrier interface (see umbra.pipeline) -------------------------------
    @property
    def carrier(self) -> Samples:
        return self.samples

    def with_carrier(self, samples: Samples) -> LoadedAudio:
        if samples.shape != self.samples.shape or samples.dtype != self.samples.dtype:
            raise ValueError("sample shape/dtype mismatch")
        return LoadedAudio(samples, self.sample_rate, self.bits_per_sample, list(self.warnings))

    def dimensions(self) -> dict[str, Any]:
        return {"width": self.frames, "height": 1, "sample_rate": self.sample_rate,
                "duration_s": round(self.duration_s, 3), "bits_per_sample": self.bits_per_sample}

    def quality(self, stego: Samples, with_ssim: bool = True) -> Any:
        from ..metrics.audio import compare_audio

        return compare_audio(self.samples, stego, self.bits_per_sample)


def is_wav(data: bytes) -> bool:
    return len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WAVE"


def load_wav(data: bytes, max_frames: int = DEFAULT_MAX_FRAMES) -> LoadedAudio:
    if not is_wav(data):
        if data[:4] == b"RF64":
            raise UnsupportedMedia("RF64 (large WAV) files are not supported")
        raise UnsupportedMedia("Not a RIFF/WAVE file")
    warnings: list[str] = []
    riff_size = struct.unpack_from("<I", data, 4)[0]
    end = min(len(data), 8 + riff_size)
    if 8 + riff_size > len(data):
        warnings.append("RIFF size exceeds the file length; the file appears truncated.")
    pos = 12
    fmt: tuple[int, int, int, int, int] | None = None
    pcm: bytes | None = None
    extra_chunks: list[str] = []
    while pos + 8 <= end:
        cid = data[pos:pos + 4]
        size = struct.unpack_from("<I", data, pos + 4)[0]
        body_start = pos + 8
        body_end = body_start + size
        if cid == b"data":
            if body_end > end:
                warnings.append("Data chunk is truncated; using the bytes present.")
                body_end = end
            if fmt is None:
                raise UnsupportedMedia("WAV data chunk precedes the format chunk")
            pcm = data[body_start:body_end]
        elif body_end > end:
            raise UnsupportedMedia("WAV chunk runs past the end of the file")
        elif cid == b"fmt ":
            fmt = _parse_fmt(data[body_start:body_end])
        else:
            extra_chunks.append(cid.decode("latin-1", "replace"))
        pos = body_end + (size & 1)  # chunks are word-aligned
        if pcm is not None:
            break
    if fmt is None or pcm is None:
        raise UnsupportedMedia("WAV file has no format or data chunk")
    channels, rate, block_align, bits, container_bytes = fmt
    frames = len(pcm) // block_align
    if frames > max_frames:
        raise ResourceLimitExceeded("Audio is too long", frames=frames, limit=max_frames)
    if len(pcm) % block_align:
        warnings.append("Data length is not a whole number of frames; "
                        "the trailing bytes are ignored.")
    if extra_chunks:
        warnings.append("Metadata chunks are not copied to the output: "
                        + ", ".join(sorted(set(extra_chunks)))[:200])
    samples = _decode(pcm[: frames * block_align], container_bytes, channels)
    return LoadedAudio(samples, rate, bits, warnings)


def _parse_fmt(b: bytes) -> tuple[int, int, int, int, int]:
    if len(b) < 16:
        raise UnsupportedMedia("WAV format chunk is too short")
    tag, channels, rate, _byte_rate, block_align, bits = struct.unpack_from("<HHIIHH", b, 0)
    if tag == FORMAT_EXTENSIBLE:
        if len(b) < 40:
            raise UnsupportedMedia("WAV extensible format chunk is too short")
        valid_bits = struct.unpack_from("<H", b, 18)[0]
        sub = b[24:40]
        if struct.unpack_from("<H", sub, 0)[0] != FORMAT_PCM or sub[2:] != _PCM_GUID_TAIL:
            raise UnsupportedMedia("Only integer PCM WAV is supported (not float or compressed)")
        if valid_bits and valid_bits != bits:
            raise UnsupportedMedia("WAV files with padded sample containers are not supported")
    elif tag != FORMAT_PCM:
        raise UnsupportedMedia("Only integer PCM WAV is supported (not float or compressed)",
                               format_tag=tag)
    if bits not in (8, 16, 24, 32):
        raise UnsupportedMedia("Unsupported bits per sample", bits=bits)
    if not 1 <= channels <= MAX_CHANNELS:
        raise UnsupportedMedia("Unsupported channel count", channels=channels)
    if not 1 <= rate <= MAX_SAMPLE_RATE:
        raise UnsupportedMedia("Unsupported sample rate", sample_rate=rate)
    container = bits // 8
    if block_align != channels * container:
        raise UnsupportedMedia("Inconsistent WAV block alignment")
    return channels, rate, block_align, bits, container


def _decode(pcm: bytes, width: int, channels: int) -> Samples:
    if width == 1:
        flat: Samples = np.frombuffer(pcm, dtype=np.uint8).copy()
    elif width == 2:
        flat = np.frombuffer(pcm, dtype="<i2").astype(np.int16)
    elif width == 3:
        raw = np.frombuffer(pcm, dtype=np.uint8).reshape(-1, 3).astype(np.int32)
        v = raw[:, 0] | (raw[:, 1] << 8) | (raw[:, 2] << 16)
        flat = np.where(v & 0x800000, v - 0x1000000, v).astype(np.int32)
    else:
        flat = np.frombuffer(pcm, dtype="<i4").astype(np.int32)
    return flat.reshape(-1, channels)


def _encode(samples: Samples, bits: int) -> bytes:
    flat = samples.reshape(-1)
    if bits == 8:
        return flat.astype(np.uint8).tobytes()
    if bits == 16:
        return flat.astype("<i2").tobytes()
    if bits == 24:
        v = flat.astype(np.int64) & 0xFFFFFF
        out = np.stack([v & 0xFF, (v >> 8) & 0xFF, (v >> 16) & 0xFF], axis=1).astype(np.uint8)
        return out.tobytes()
    return flat.astype("<i4").tobytes()


def save_wav(audio: LoadedAudio) -> bytes:
    """Write canonical PCM WAV (format tag 1, or EXTENSIBLE for >2 channels or >16 bits)."""
    ch, bits = audio.channels, audio.bits_per_sample
    block = ch * bits // 8
    pcm = _encode(audio.samples, bits)
    extensible = ch > 2 or bits > 16
    if extensible:
        fmt = struct.pack("<HHIIHHHHI", FORMAT_EXTENSIBLE, ch, audio.sample_rate,
                          audio.sample_rate * block, block, bits, 22, bits, 0)
        fmt += struct.pack("<H", FORMAT_PCM) + _PCM_GUID_TAIL
    else:
        fmt = struct.pack("<HHIIHH", FORMAT_PCM, ch, audio.sample_rate,
                          audio.sample_rate * block, block, bits)
    body = b"WAVE" + b"fmt " + struct.pack("<I", len(fmt)) + fmt
    body += b"data" + struct.pack("<I", len(pcm)) + pcm + (b"\0" if len(pcm) & 1 else b"")
    return b"RIFF" + struct.pack("<I", len(body)) + body
