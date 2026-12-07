"""Forensic toolkit: metadata, lossless scrubbing, ELA, bit planes, hidden data, image diff.

Every function takes untrusted bytes, decodes only with the hardened loaders, and never executes
or interprets carved content. Outputs are plain data (dicts, PNG bytes) for the API layer.
"""

from __future__ import annotations

import io
import math
import struct
import warnings
from dataclasses import asdict, dataclass
from typing import Any

import numpy as np
from PIL import ExifTags, Image

from ..core.errors import InvalidParameter, UnsupportedMedia
from ..image.io import ANALYSIS_FORMATS, array_to_png, load_image, sniff_image_format

MAX_VALUE_CHARS = 400
MAX_FINDINGS = 50

# --------------------------------------------------------------------------------------------
# Metadata
# --------------------------------------------------------------------------------------------

_SENSITIVE = {"GPSInfo", "Make", "Model", "BodySerialNumber", "CameraOwnerName", "LensSerialNumber",
              "Software", "Artist", "Copyright", "HostComputer", "DateTimeOriginal",
              "ImageUniqueID"}


def _clean(v: Any) -> Any:
    if isinstance(v, bytes):
        printable = len(v) < 200 and all(32 <= b < 127 or b in (9, 10, 13, 0) for b in v)
        text = v.decode("utf-8", "replace") if printable else None
        return text.rstrip("\x00") if text is not None else f"<{len(v)} bytes>"
    if isinstance(v, tuple | list):
        return [_clean(x) for x in v][:32]
    if isinstance(v, float):
        return round(v, 6) if math.isfinite(v) else str(v)
    if isinstance(v, int | str):
        return v if not isinstance(v, str) else v[:MAX_VALUE_CHARS]
    try:
        return round(float(v), 6)  # IFDRational
    except (TypeError, ValueError, ZeroDivisionError):
        return str(v)[:MAX_VALUE_CHARS]


def _dms(value: Any, ref: Any) -> float | None:
    try:
        d, m, s = (float(x) for x in value)
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    deg = d + m / 60 + s / 3600
    return round(-deg if str(ref).upper() in {"S", "W"} else deg, 6)


def metadata(data: bytes) -> dict[str, Any]:
    fmt = sniff_image_format(data)
    if fmt is None:
        raise UnsupportedMedia("Metadata inspection supports PNG, JPEG, BMP, GIF, TIFF and WEBP")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            img = Image.open(io.BytesIO(data))
            width, height = img.size
            exif = img.getexif()
        except Exception as exc:
            raise UnsupportedMedia("The image could not be parsed") from exc

    tags: dict[str, Any] = {}
    for tag_id, value in exif.items():
        tags[ExifTags.TAGS.get(tag_id, f"Tag 0x{tag_id:04x}")] = _clean(value)
    for ifd_id in (ExifTags.IFD.Exif, ExifTags.IFD.Interop):
        try:
            for tag_id, value in exif.get_ifd(ifd_id).items():
                tags[ExifTags.TAGS.get(tag_id, f"Tag 0x{tag_id:04x}")] = _clean(value)
        except Exception:  # noqa: S112 - malformed sub-IFD: skip it
            continue
    gps: dict[str, Any] = {}
    location = None
    try:
        raw_gps = exif.get_ifd(ExifTags.IFD.GPSInfo)
    except Exception:
        raw_gps = {}
    if raw_gps:
        named = {ExifTags.GPSTAGS.get(k, str(k)): v for k, v in raw_gps.items()}
        gps = {k: _clean(v) for k, v in named.items()}
        lat = _dms(named.get("GPSLatitude"), named.get("GPSLatitudeRef"))
        lon = _dms(named.get("GPSLongitude"), named.get("GPSLongitudeRef"))
        if lat is not None and lon is not None and -90 <= lat <= 90 and -180 <= lon <= 180:
            location = {"latitude": lat, "longitude": lon}
        tags.pop("GPSInfo", None)

    text_chunks = {str(k)[:80]: _clean(v) for k, v in img.info.items()
                   if k not in {"exif", "icc_profile", "dpi", "transparency", "gamma", "duration",
                                "loop", "background", "jfif", "jfif_version", "jfif_unit",
                                "jfif_density", "progressive", "progression", "adobe",
                                "adobe_transform", "xmp", "photoshop", "aspect", "compression"}}
    findings = []
    if location:
        findings.append({"level": "high",
                         "text": "GPS location embedded: the image reveals where it was taken."})
    present = sorted(_SENSITIVE & set(tags))
    if present:
        findings.append({"level": "medium",
                         "text": "Identifying fields present: " + ", ".join(present) + "."})
    if "Software" in tags:
        findings.append({"level": "info", "text": f"Processed with software: {tags['Software']}."})
    if img.info.get("xmp"):
        findings.append({"level": "info",
                         "text": "XMP metadata packet present (editing history may be included)."})
    if fmt == "JPEG" and b"\xff\xd8\xff" in data[2:65536] and "JPEGInterchangeFormat" in tags:
        findings.append({"level": "info", "text": "An embedded EXIF thumbnail is present; it "
                                                  "may show an earlier version of the image."})
    if not tags and not text_chunks and not img.info.get("xmp"):
        findings.append({"level": "ok", "text": "No EXIF, text or XMP metadata found."})
    return {
        "format": fmt, "width": width, "height": height, "mode": img.mode,
        "exif": tags, "gps": gps, "location": location, "text": text_chunks,
        "icc_profile": bool(img.info.get("icc_profile")), "xmp": bool(img.info.get("xmp")),
        "findings": findings,
    }


# --------------------------------------------------------------------------------------------
# Lossless metadata scrubbing
# --------------------------------------------------------------------------------------------

_PNG_KEEP = {b"IHDR", b"PLTE", b"IDAT", b"IEND", b"tRNS", b"gAMA", b"cHRM", b"sRGB", b"sBIT",
             b"pHYs"}


def _scrub_png(data: bytes) -> tuple[bytes, list[str]]:
    out, removed, pos = [data[:8]], [], 8
    while pos + 12 <= len(data):
        (length,) = struct.unpack(">I", data[pos:pos + 4])
        ctype = data[pos + 4:pos + 8]
        end = pos + 12 + length
        if end > len(data):
            raise UnsupportedMedia("Truncated PNG chunk")
        if ctype in _PNG_KEEP:
            out.append(data[pos:end])
        else:
            removed.append(ctype.decode("latin-1"))
        pos = end
        if ctype == b"IEND":
            break
    if pos < len(data):
        removed.append(f"{len(data) - pos} bytes after IEND")
    return b"".join(out), removed


def _jpeg_segments(data: bytes) -> tuple[list[tuple[int, int, int]], int]:
    """(marker, start, end) for every segment, and the offset just past EOI."""
    if data[:2] != b"\xff\xd8":
        raise UnsupportedMedia("Not a JPEG")
    segs: list[tuple[int, int, int]] = [(0xD8, 0, 2)]
    pos = 2
    n = len(data)
    while pos < n:
        if data[pos] != 0xFF:
            raise UnsupportedMedia("Corrupt JPEG marker structure")
        while pos < n and data[pos] == 0xFF:
            pos += 1
        if pos >= n:
            break
        marker = data[pos]
        start = pos - 1
        pos += 1
        if marker == 0xD9:
            segs.append((marker, start, pos))
            return segs, pos
        if 0xD0 <= marker <= 0xD7 or marker == 0x01:
            segs.append((marker, start, pos))
            continue
        if pos + 2 > n:
            raise UnsupportedMedia("Truncated JPEG segment")
        (length,) = struct.unpack(">H", data[pos:pos + 2])
        seg_end = pos + length
        if marker == 0xDA:  # start of scan: entropy-coded data follows until the next real marker
            scan = seg_end
            while scan + 1 < n:
                if data[scan] == 0xFF and data[scan + 1] not in (0x00, *range(0xD0, 0xD8)) \
                        and data[scan + 1] != 0xFF:
                    break
                scan += 1
            segs.append((marker, start, scan))
            pos = scan
            continue
        segs.append((marker, start, seg_end))
        pos = seg_end
    raise UnsupportedMedia("JPEG has no end-of-image marker")


def _scrub_jpeg(data: bytes) -> tuple[bytes, list[str]]:
    segs, end = _jpeg_segments(data)
    out, removed = [], []
    for marker, s, e in segs:
        if 0xE1 <= marker <= 0xEF or marker == 0xFE:
            names = {0xE1: "APP1 (EXIF/XMP)", 0xED: "APP13 (IPTC/Photoshop)",
                     0xE2: "APP2 (ICC/FlashPix)", 0xFE: "COM (comment)"}
            label = names.get(marker, f"APP{marker - 0xE0}")
            if marker == 0xE2 and data[s + 4:s + 16] == b"ICC_PROFILE\x00":
                out.append(data[s:e])  # colour profile: keep, it changes how pixels look
                continue
            removed.append(label)
        else:
            out.append(data[s:e])
    if end < len(data):
        removed.append(f"{len(data) - end} bytes after EOI")
    return b"".join(out), removed


def scrub(data: bytes) -> tuple[bytes, str, list[str]]:
    """Remove metadata without touching pixel data. Returns (bytes, format, removed items).

    PNG and JPEG are rewritten at the byte level (no re-encoding, so JPEG quality is unchanged).
    Other formats are decoded and re-saved as PNG, which carries no metadata.
    """
    fmt = sniff_image_format(data)
    if fmt == "PNG":
        out, removed = _scrub_png(data)
        return out, "PNG", removed
    if fmt == "JPEG":
        out, removed = _scrub_jpeg(data)
        return out, "JPEG", removed
    if fmt in ANALYSIS_FORMATS:
        img = load_image(data, allowed_formats=ANALYSIS_FORMATS)
        px = img.pixels if img.pixels.shape[2] == 3 else img.pixels[:, :, 0]
        return array_to_png(np.ascontiguousarray(px)), "PNG", [f"{fmt} container (re-saved as PNG)"]
    raise UnsupportedMedia("Scrubbing supports PNG, JPEG, BMP, GIF, TIFF and WEBP")


# --------------------------------------------------------------------------------------------
# Error level analysis
# --------------------------------------------------------------------------------------------

def ela(data: bytes, quality: int = 90) -> dict[str, Any]:
    """Re-save as JPEG at ``quality`` and amplify the difference. Regions edited after the last
    JPEG save often recompress differently and stand out. An indication, never proof."""
    if not 50 <= quality <= 98:
        raise InvalidParameter("quality must be between 50 and 98")
    img = load_image(data, allowed_formats=ANALYSIS_FORMATS)
    rgb = img.pixels if img.pixels.shape[2] == 3 else np.repeat(img.pixels, 3, axis=2)
    buf = io.BytesIO()
    Image.fromarray(rgb).save(buf, "JPEG", quality=quality)
    again = np.asarray(Image.open(io.BytesIO(buf.getvalue())).convert("RGB"), dtype=np.int16)
    diff = np.abs(rgb.astype(np.int16) - again).max(axis=2)
    peak = int(diff.max())
    scale = 255.0 / max(peak, 1)
    vis = np.clip(diff * scale, 0, 255).astype(np.uint8)
    lum = vis[:, :, None].repeat(3, axis=2)
    notes = []
    if img.format != "JPEG":
        notes.append(f"The source is {img.format}, not JPEG: ELA is most meaningful for "
                     "JPEG photos.")
    return {"png": array_to_png(lum), "max_error": peak, "mean_error": round(float(diff.mean()), 3),
            "scale": round(scale, 2), "quality": quality, "format": img.format, "notes": notes}


# --------------------------------------------------------------------------------------------
# Bit planes
# --------------------------------------------------------------------------------------------

def bit_plane(data: bytes, channel: str, bit: int) -> dict[str, Any]:
    if not 0 <= bit <= 7:
        raise InvalidParameter("bit must be 0..7")
    img = load_image(data, allowed_formats=ANALYSIS_FORMATS)
    px = img.pixels
    names = ["R", "G", "B"] if px.shape[2] == 3 else ["L"]
    if channel == "A":
        if img.alpha is None:
            raise InvalidParameter("The image has no alpha channel")
        plane_src = img.alpha
    elif channel in names:
        plane_src = px[:, :, names.index(channel)]
    else:
        allowed = names + (["A"] if img.alpha is not None else [])
        raise InvalidParameter(f"channel must be one of {', '.join(allowed)}")
    plane = ((plane_src >> bit) & 1).astype(np.uint8)
    ones = float(plane.mean())
    out = (plane * 255)[:, :, None].repeat(3, axis=2)
    return {"png": array_to_png(out), "channel": channel, "bit": bit, "ones_ratio": round(ones, 4),
            "channels": names + (["A"] if img.alpha is not None else []),
            "width": int(px.shape[1]), "height": int(px.shape[0])}


# --------------------------------------------------------------------------------------------
# Hidden data: trailing bytes and embedded file signatures
# --------------------------------------------------------------------------------------------

@dataclass
class Finding:
    offset: int
    length: int
    kind: str
    label: str
    where: str  # "trailing" | "inside"
    note: str = ""


_EMBEDDED = [
    (b"\x89PNG\r\n\x1a\n", "png", "PNG image"),
    (b"\xff\xd8\xff", "jpeg", "JPEG image"),
    (b"GIF89a", "gif", "GIF image"), (b"GIF87a", "gif", "GIF image"),
    (b"%PDF-", "pdf", "PDF document"),
    (b"PK\x03\x04", "zip", "ZIP archive (or DOCX/XLSX/JAR/APK)"),
    (b"7z\xbc\xaf\x27\x1c", "7z", "7-Zip archive"),
    (b"Rar!\x1a\x07", "rar", "RAR archive"),
    (b"\x1f\x8b\x08", "gzip", "Gzip stream"),
    (b"\x7fELF", "elf", "ELF executable"),
    (b"RIFF", "riff", "RIFF container (WAV/AVI/WEBP)"),
    (b"OggS", "ogg", "Ogg media"), (b"fLaC", "flac", "FLAC audio"),
    (b"ID3", "mp3", "MP3 audio (ID3)"),
    (b"-----BEGIN ", "pem", "PEM block (key or certificate)"),
]


def _structural_end(data: bytes, fmt: str | None) -> int | None:
    try:
        if fmt == "PNG":
            idx = data.find(b"IEND")
            return idx + 8 if idx >= 0 else None
        if fmt == "JPEG":
            return _jpeg_segments(data)[1]
        if fmt == "BMP" and len(data) >= 6:
            return int(struct.unpack("<I", data[2:6])[0])
        if data[:4] == b"RIFF" and len(data) >= 8:
            return 8 + int(struct.unpack("<I", data[4:8])[0])
        if data[:5] == b"%PDF-":
            idx = data.rfind(b"%%EOF")
            return idx + 5 if idx >= 0 else None
    except UnsupportedMedia:
        return None
    return None


def _png_len(data: bytes, start: int) -> int | None:
    idx = data.find(b"IEND", start)
    return idx + 8 - start if idx >= 0 else None


def scan_hidden(data: bytes) -> dict[str, Any]:
    fmt = sniff_image_format(data)
    end = _structural_end(data, fmt)
    findings: list[Finding] = []
    if end is not None and 0 < end < len(data):
        tail = data[end:]
        if tail.strip(b"\x00\r\n\t ") != b"":
            from .filetype import identify

            ft = identify(tail)
            note = ("Bytes appended after the format's end marker are ignored by viewers and are "
                    "a classic hiding place.")
            findings.append(Finding(end, len(tail), "trailing",
                                    f"Data after end of file: {ft.label}", "trailing", note))
    for magic, kind, label in _EMBEDDED:
        start = 1
        while len(findings) < MAX_FINDINGS:
            i = data.find(magic, start)
            if i < 0:
                break
            start = i + 1
            if any(f.offset == i for f in findings):
                continue  # already reported as the trailing-data finding at this offset
            if kind == "jpeg" and fmt == "JPEG" and end is not None and i < end:
                where, note = "inside", "Inside the image structure: usually the EXIF thumbnail."
            else:
                where = "trailing" if end is not None and i >= end else "inside"
                note = ""
            if kind == "riff" and data[i + 8:i + 12] not in (b"WAVE", b"AVI ", b"WEBP"):
                continue
            length = len(data) - i
            if kind == "png":
                length = _png_len(data, i) or length
            findings.append(Finding(i, length, kind, label, where, note))
    findings.sort(key=lambda f: f.offset)
    verdict = ("Hidden or appended content found." if any(f.where == "trailing" for f in findings)
               else "Embedded signatures found inside the file; review them." if findings
               else "No appended data or embedded file signatures found.")
    return {"format": fmt, "size": len(data), "structural_end": end, "verdict": verdict,
            "findings": [asdict(f) for f in findings[:MAX_FINDINGS]]}


def carve(data: bytes, offset: int, length: int) -> bytes:
    if offset < 0 or length <= 0 or offset + length > len(data):
        raise InvalidParameter("offset/length outside the file")
    return data[offset:offset + length]


# --------------------------------------------------------------------------------------------
# Image difference
# --------------------------------------------------------------------------------------------

def image_diff(a: bytes, b: bytes, amplify: int = 0) -> dict[str, Any]:
    ia = load_image(a, allowed_formats=ANALYSIS_FORMATS)
    ib = load_image(b, allowed_formats=ANALYSIS_FORMATS)
    if ia.pixels.shape != ib.pixels.shape:
        raise InvalidParameter("The images differ in size or channels",
                               a=list(ia.pixels.shape), b=list(ib.pixels.shape))
    d = np.abs(ia.pixels.astype(np.int16) - ib.pixels.astype(np.int16))
    per_px = d.max(axis=2)
    changed = int((per_px > 0).sum())
    total = int(per_px.size)
    peak = int(per_px.max())
    mse = float((d.astype(np.float64) ** 2).mean())
    psnr = None if mse == 0 else round(10 * math.log10(255 ** 2 / mse), 2)
    gain = amplify if amplify > 0 else (255 // max(peak, 1))
    vis = np.clip(d * gain, 0, 255).astype(np.uint8)
    if vis.shape[2] == 1:
        vis = vis.repeat(3, axis=2)
    mask = np.zeros((*per_px.shape, 3), np.uint8)
    mask[per_px > 0] = (255, 64, 64)
    return {"png": array_to_png(vis), "mask_png": array_to_png(mask), "changed_pixels": changed,
            "total_pixels": total, "changed_ratio": round(changed / total, 6), "max_diff": peak,
            "psnr_db": psnr, "gain": gain, "identical": changed == 0,
            "width": int(ia.pixels.shape[1]), "height": int(ia.pixels.shape[0])}


__all__ = ["bit_plane", "carve", "ela", "image_diff", "metadata", "scan_hidden", "scrub"]
