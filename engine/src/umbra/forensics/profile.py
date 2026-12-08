"""File profiling: content-based type, extension mismatch, entropy map and printable strings.

Works on any file. Nothing is decoded beyond magic bytes (ZIP names only, via ``identify``) and
nothing is executed. Strings are returned as data for display, never interpreted.
"""

from __future__ import annotations

import math
import re
from typing import Any

import numpy as np
import numpy.typing as npt

from .filetype import identify

MAX_BLOCKS = 512
MIN_BLOCK = 256
MAX_STRINGS = 300
MAX_INTERESTING = 100
MAX_STRING_CHARS = 200
MAX_REGIONS = 20
HIGH_ENTROPY = 7.2  # bits per byte
LOW_ENTROPY = 1.0

# Extension -> content types it should contain. Unknown extensions are not judged.
_EXPECTED: dict[str, set[str]] = {
    "png": {"image/png"}, "jpg": {"image/jpeg"}, "jpeg": {"image/jpeg"}, "jpe": {"image/jpeg"},
    "gif": {"image/gif"}, "bmp": {"image/bmp"}, "tif": {"image/tiff"}, "tiff": {"image/tiff"},
    "webp": {"image/webp"}, "pdf": {"application/pdf"}, "zip": {"application/zip"},
    "docx": {"application/vnd.openxmlformats-officedocument.wordprocessingml.document"},
    "xlsx": {"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"},
    "pptx": {"application/vnd.openxmlformats-officedocument.presentationml.presentation"},
    "gz": {"application/gzip"}, "7z": {"application/x-7z-compressed"},
    "rar": {"application/vnd.rar"},
    "wav": {"audio/wav"}, "mp3": {"audio/mpeg"}, "flac": {"audio/flac"}, "ogg": {"audio/ogg"},
    "mp4": {"video/mp4"}, "mov": {"video/mp4"}, "m4a": {"video/mp4"}, "avi": {"video/x-msvideo"},
    "mkv": {"video/x-matroska"}, "webm": {"video/x-matroska"},
    "txt": {"text/plain"}, "csv": {"text/plain"}, "log": {"text/plain"}, "md": {"text/plain"},
    "json": {"text/plain"}, "xml": {"text/plain"}, "html": {"text/plain"}, "htm": {"text/plain"},
    "exe": {"application/vnd.microsoft.portable-executable"},
    "dll": {"application/vnd.microsoft.portable-executable"},
}

_ASCII = re.compile(rb"[\x20-\x7e]{6,}")
_UTF16 = re.compile(rb"(?:[\x20-\x7e]\x00){6,}")
_TAGS: list[tuple[str, re.Pattern[str]]] = [
    ("pem", re.compile(r"-----BEGIN [A-Z ]+-----")),
    ("url", re.compile(r"\b(?:https?|ftp)://[^\s\"'<>]{4,}", re.I)),
    ("email", re.compile(r"\b[\w.+-]{1,64}@[\w-]{1,63}(?:\.[\w-]{1,63})+\b")),
    ("ip", re.compile(r"\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b")),
    ("keyword", re.compile(r"pass(?:word|wd)?|secret|token|api[_-]?key|private|flag\{", re.I)),
    ("base64", re.compile(r"^[A-Za-z0-9+/]{40,}={0,2}$")),
]


def _entropy(counts: npt.NDArray[Any], n: int) -> float:
    """Shannon entropy in bits per byte with the Miller-Madow small-sample correction.

    A plain estimate from a 256-byte block reads about 7.3 bits even for perfectly random data;
    the correction removes that bias so block values are comparable whatever the block size.
    """
    if n == 0:
        return 0.0
    nz = counts[counts > 0]
    p = nz / n
    h = float(-(p * np.log2(p)).sum()) + (len(nz) - 1) / (2 * n * math.log(2))
    return min(h, 8.0)


def _regions(values: list[float], block: int, size: int, test: Any) -> list[dict[str, int]]:
    out: list[dict[str, int]] = []
    start = None
    for i, v in enumerate([*values, None]):
        hit = v is not None and test(v)
        if hit and start is None:
            start = i
        elif not hit and start is not None:
            end = min(i * block, size)
            out.append({"offset": start * block, "length": end - start * block})
            start = None
    out.sort(key=lambda r: -r["length"])
    return out[:MAX_REGIONS]


def _tag(text: str) -> str | None:
    for name, rx in _TAGS:
        if rx.search(text):
            return name
    return None


def strings(data: bytes) -> dict[str, Any]:
    found: list[dict[str, Any]] = []
    interesting: list[dict[str, Any]] = []
    total = 0
    for enc, rx, width in (("ascii", _ASCII, 1), ("utf-16le", _UTF16, 2)):
        for m in rx.finditer(data):
            total += 1
            raw = m.group()
            text = (raw.decode("ascii") if width == 1 else raw.decode("utf-16le"))
            item = {"offset": m.start(), "encoding": enc, "length": len(text),
                    "text": text[:MAX_STRING_CHARS], "tag": _tag(text[:4096])}
            if len(found) < MAX_STRINGS:
                found.append(item)
            if item["tag"] and len(interesting) < MAX_INTERESTING:
                interesting.append(item)
            if len(found) >= MAX_STRINGS and len(interesting) >= MAX_INTERESTING:
                break
    found.sort(key=lambda s: s["offset"])
    interesting.sort(key=lambda s: s["offset"])
    return {"total": total, "truncated": total > len(found), "strings": found,
            "interesting": interesting}


def file_profile(data: bytes, filename: str = "") -> dict[str, Any]:
    size = len(data)
    ft = identify(data)
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    expected = _EXPECTED.get(ext)
    mismatch = bool(expected) and ft.mime not in (expected or set())

    arr = np.frombuffer(data, dtype=np.uint8)
    hist = np.bincount(arr, minlength=256)
    block = max(MIN_BLOCK, math.ceil(size / MAX_BLOCKS)) if size else MIN_BLOCK
    blocks = [round(_entropy(np.bincount(arr[i:i + block], minlength=256),
                             len(arr[i:i + block])), 3) for i in range(0, size, block)]

    overall = _entropy(hist, size)
    if overall >= HIGH_ENTROPY:
        reading = ("Very high entropy throughout: compressed or encrypted content. Expected for "
                   "JPEG, PNG, ZIP and similar formats; unusual for text or uncompressed media.")
    elif overall <= LOW_ENTROPY:
        reading = "Very low entropy: mostly repeated bytes or padding."
    else:
        reading = "Mixed entropy: structured content with some compressed or random regions."
    notes = []
    if mismatch:
        notes.append(f"The .{ext} extension does not match the content ({ft.label}). Renaming is a "
                     "common way to disguise a file.")
    if ft.category == "executable":
        notes.append("The content is executable code. Umbra never runs it.")
    return {
        "size": size, "filename": filename[:200], "extension": ext,
        "type": {"mime": ft.mime, "label": ft.label, "category": ft.category},
        "extension_mismatch": mismatch, "expected_for_extension": sorted(expected or []),
        "entropy": round(overall, 4), "entropy_reading": reading,
        "block_size": block, "block_entropy": blocks,
        "high_entropy_regions": _regions(blocks, block, size, lambda v: v >= HIGH_ENTROPY),
        "low_entropy_regions": _regions(blocks, block, size, lambda v: v <= LOW_ENTROPY),
        "byte_histogram": hist.astype(int).tolist(),
        "printable_ratio": round(float(((arr >= 0x20) & (arr <= 0x7E)).mean()) if size else 0.0, 4),
        "null_ratio": round(float((arr == 0).mean()) if size else 0.0, 4),
        "strings": strings(data), "notes": notes,
    }
