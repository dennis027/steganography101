"""JPEG structure: quantization tables, estimated quality, chroma subsampling and segments.

Only the marker structure is parsed (no pixel decoding). The quality estimate compares each table
with the IJG/libjpeg reference tables (ITU-T T.81 Annex K) scaled for quality 1-100; a table that
matches none exactly was made by other software and the estimate is labelled approximate.
"""

from __future__ import annotations

import struct
from typing import Any

from ..core.errors import UnsupportedMedia
from .toolkit import _jpeg_segments

# Annex K tables in natural (row-major) order.
STD_LUMA = [
    16, 11, 10, 16, 24, 40, 51, 61, 12, 12, 14, 19, 26, 58, 60, 55,
    14, 13, 16, 24, 40, 57, 69, 56, 14, 17, 22, 29, 51, 87, 80, 62,
    18, 22, 37, 56, 68, 109, 103, 77, 24, 35, 55, 64, 81, 104, 113, 92,
    49, 64, 78, 87, 103, 121, 120, 101, 72, 92, 95, 98, 112, 100, 103, 99,
]
STD_CHROMA = [
    17, 18, 24, 47, 99, 99, 99, 99, 18, 21, 26, 66, 99, 99, 99, 99,
    24, 26, 56, 99, 99, 99, 99, 99, 47, 66, 99, 99, 99, 99, 99, 99,
    *([99] * 32),
]
# Natural-order index of each zig-zag position (tables are stored zig-zag in DQT).
ZIGZAG = [
    0, 1, 8, 16, 9, 2, 3, 10, 17, 24, 32, 25, 18, 11, 4, 5, 12, 19, 26, 33, 40, 48, 41, 34, 27,
    20, 13, 6, 7, 14, 21, 28, 35, 42, 49, 56, 57, 50, 43, 36, 29, 22, 15, 23, 30, 37, 44, 51, 58,
    59, 52, 45, 38, 31, 39, 46, 53, 60, 61, 54, 47, 55, 62, 63,
]

_SOF = {0xC0: "Baseline", 0xC1: "Extended sequential", 0xC2: "Progressive", 0xC3: "Lossless",
        0xC5: "Differential sequential", 0xC6: "Differential progressive",
        0xC7: "Differential lossless", 0xC9: "Arithmetic sequential",
        0xCA: "Arithmetic progressive", 0xCB: "Arithmetic lossless"}


def scaled_table(std: list[int], quality: int) -> list[int]:
    """libjpeg's jpeg_quality_scaling + table scaling (with baseline clamp to 1..255)."""
    q = min(max(quality, 1), 100)
    scale = 5000 // q if q < 50 else 200 - 2 * q
    return [min(max((v * scale + 50) // 100, 1), 255) for v in std]


def estimate_quality(table_natural: list[int], std: list[int]) -> tuple[int, bool, float]:
    """(best quality, exact match, mean absolute difference at that quality)."""
    best = (50, False, float("inf"))
    for q in range(1, 101):
        diff = sum(abs(a - b) for a, b in zip(table_natural, scaled_table(std, q), strict=True))
        if diff < best[2] or (diff == best[2] and q > best[0]):
            best = (q, diff == 0, float(diff))
    return best[0], best[1], round(best[2] / 64, 3)


def _parse_dqt(body: bytes) -> list[dict[str, Any]]:
    out, pos = [], 0
    while pos < len(body):
        pq, tq = body[pos] >> 4, body[pos] & 0x0F
        pos += 1
        width = 2 if pq else 1
        need = 64 * width
        if pos + need > len(body):
            raise UnsupportedMedia("Truncated quantization table")
        zz = (list(struct.unpack(f">{64}H", body[pos:pos + need])) if width == 2
              else list(body[pos:pos + need]))
        pos += need
        natural = [0] * 64
        for i, idx in enumerate(ZIGZAG):
            natural[idx] = zz[i]
        out.append({"id": tq, "precision_bits": 16 if pq else 8, "values": natural})
    return out


def _subsampling(components: list[dict[str, int]]) -> str:
    if len(components) == 1:
        return "Greyscale"
    if len(components) < 3:
        return "Unusual component layout"
    y, cb, cr = components[0], components[1], components[2]
    if (cb["h"], cb["v"]) != (cr["h"], cr["v"]) or (cb["h"], cb["v"]) != (1, 1):
        return f"Custom ({y['h']}x{y['v']}, {cb['h']}x{cb['v']}, {cr['h']}x{cr['v']})"
    return {(1, 1): "4:4:4", (2, 1): "4:2:2", (1, 2): "4:4:0", (2, 2): "4:2:0",
            (4, 1): "4:1:1"}.get((y["h"], y["v"]), f"Custom ({y['h']}x{y['v']})")


def _app_label(marker: int, body: bytes) -> str:
    if marker == 0xE0:
        return "JFIF header" if body.startswith(b"JFIF\x00") else (
            "JFIF extension (thumbnail)" if body.startswith(b"JFXX\x00") else "APP0")
    if marker == 0xE1:
        if body.startswith(b"Exif\x00"):
            return "EXIF metadata"
        if body.startswith(b"http://ns.adobe.com/xap/1.0/"):
            return "XMP metadata"
        return "APP1"
    if marker == 0xE2:
        return "ICC colour profile" if body.startswith(b"ICC_PROFILE\x00") else "APP2"
    if marker == 0xED:
        return "Photoshop / IPTC" if body.startswith(b"Photoshop 3.0\x00") else "APP13"
    if marker == 0xEE:
        return "Adobe colour transform" if body.startswith(b"Adobe") else "APP14"
    return f"APP{marker - 0xE0}"


def analyse_jpeg(data: bytes) -> dict[str, Any]:
    segs, end = _jpeg_segments(data)
    tables: list[dict[str, Any]] = []
    frame: dict[str, Any] | None = None
    segments: list[dict[str, Any]] = []
    comments: list[str] = []
    restart_interval = 0
    for marker, s, e in segs:
        body = data[s + 4:e] if marker not in (0xD8, 0xD9) and not 0xD0 <= marker <= 0xD7 else b""
        if marker == 0xDB:
            tables.extend(_parse_dqt(body))
        elif marker in _SOF and frame is None and len(body) >= 6:
            prec, h, w, n = struct.unpack(">BHHB", body[:6])
            comps = []
            for i in range(n):
                cid, hv, tq = body[6 + 3 * i:9 + 3 * i]
                comps.append({"id": cid, "h": hv >> 4, "v": hv & 0x0F, "table": tq})
            frame = {"process": _SOF[marker], "precision_bits": prec, "width": w, "height": h,
                     "components": comps}
        elif marker == 0xDD and len(body) >= 2:
            restart_interval = struct.unpack(">H", body[:2])[0]
        elif marker == 0xFE:
            comments.append(body[:200].decode("latin-1"))
        if 0xE0 <= marker <= 0xEF:
            segments.append({"marker": f"APP{marker - 0xE0}", "label": _app_label(marker, body),
                             "offset": s, "length": e - s})
        elif marker == 0xFE:
            segments.append({"marker": "COM", "label": "Comment", "offset": s, "length": e - s})
    if frame is None:
        raise UnsupportedMedia("JPEG has no frame header")

    estimates = []
    for t in tables:
        std = STD_LUMA if t["id"] == 0 else STD_CHROMA
        q, exact, mad = estimate_quality(t["values"], std)
        estimates.append({**t, "quality": q, "standard": exact, "mean_abs_diff": mad,
                          "kind": "luminance" if t["id"] == 0 else "chrominance"})
    luma = next((t for t in estimates if t["id"] == 0), estimates[0] if estimates else None)
    all_std = bool(estimates) and all(t["standard"] for t in estimates)
    notes = []
    if not estimates:
        notes.append("No quantization tables were found.")
    elif all_std:
        notes.append("The tables are the libjpeg reference tables scaled to one quality "
                     "setting: typical of libjpeg-based encoders (many apps, PIL, GIMP, "
                     "ImageMagick).")
    else:
        notes.append("The tables are not libjpeg's reference tables, so the quality is an "
                     "approximation. Cameras, phones and Photoshop use their own tables; comparing "
                     "them with a known device's output can support a provenance claim.")
    if luma and luma["quality"] >= 98:
        notes.append("Near-lossless quantization: little compression has been applied.")
    if end < len(data):
        notes.append(f"{len(data) - end} bytes follow the end-of-image marker.")
    return {
        "frame": frame, "subsampling": _subsampling(frame["components"]),
        "progressive": "progressive" in frame["process"].lower(),
        "restart_interval": restart_interval,
        "estimated_quality": luma["quality"] if luma else None,
        "quality_exact": all_std, "tables": estimates, "segments": segments,
        "comments": comments, "trailing_bytes": max(len(data) - end, 0), "notes": notes,
    }
