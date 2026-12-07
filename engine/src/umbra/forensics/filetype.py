"""Content-based file type identification (never trusts extensions).

Used for payload policy (which file types may be hidden), for labelling
extracted payloads and for evidence registration.
"""

from __future__ import annotations

import zipfile
from dataclasses import dataclass
from io import BytesIO


@dataclass(frozen=True)
class FileType:
    mime: str
    label: str
    category: str  # document | archive | image | audio | video | text | executable | unknown


_SIGNATURES: list[tuple[int, bytes, FileType]] = [
    (0, b"%PDF-", FileType("application/pdf", "PDF document", "document")),
    (0, b"\x89PNG\r\n\x1a\n", FileType("image/png", "PNG image", "image")),
    (0, b"\xff\xd8\xff", FileType("image/jpeg", "JPEG image", "image")),
    (0, b"GIF87a", FileType("image/gif", "GIF image", "image")),
    (0, b"GIF89a", FileType("image/gif", "GIF image", "image")),
    (0, b"BM", FileType("image/bmp", "BMP image", "image")),
    (0, b"II*\x00", FileType("image/tiff", "TIFF image", "image")),
    (0, b"MM\x00*", FileType("image/tiff", "TIFF image", "image")),
    (0, b"\x1f\x8b", FileType("application/gzip", "Gzip archive", "archive")),
    (0, b"7z\xbc\xaf\x27\x1c", FileType("application/x-7z-compressed", "7-Zip archive", "archive")),
    (0, b"Rar!\x1a\x07", FileType("application/vnd.rar", "RAR archive", "archive")),
    (0, b"ID3", FileType("audio/mpeg", "MP3 audio", "audio")),
    (0, b"fLaC", FileType("audio/flac", "FLAC audio", "audio")),
    (0, b"OggS", FileType("audio/ogg", "Ogg media", "audio")),
    (0, b"\x1aE\xdf\xa3", FileType("video/x-matroska", "Matroska/WebM video", "video")),
    (0, b"MZ", FileType("application/vnd.microsoft.portable-executable", "Windows executable",
                        "executable")),
    (0, b"\x7fELF", FileType("application/x-executable", "ELF executable", "executable")),
    (0, b"\xcf\xfa\xed\xfe", FileType("application/x-mach-binary", "Mach-O executable",
                                      "executable")),
    (0, b"#!", FileType("text/x-script", "Script with interpreter line", "executable")),
]

UNKNOWN = FileType("application/octet-stream", "Unknown binary data", "unknown")
TEXT = FileType("text/plain", "Plain text", "text")
ZIP = FileType("application/zip", "ZIP archive", "archive")

_OOXML = {
    "word/": FileType("application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                      "Word document (DOCX)", "document"),
    "xl/": FileType("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    "Excel workbook (XLSX)", "document"),
    "ppt/": FileType("application/vnd.openxmlformats-officedocument.presentationml.presentation",
                     "PowerPoint presentation (PPTX)", "document"),
}


def _riff(data: bytes) -> FileType | None:
    if data[:4] != b"RIFF" or len(data) < 12:
        return None
    kind = data[8:12]
    if kind == b"WAVE":
        return FileType("audio/wav", "WAV audio", "audio")
    if kind == b"WEBP":
        return FileType("image/webp", "WebP image", "image")
    if kind == b"AVI ":
        return FileType("video/x-msvideo", "AVI video", "video")
    return None


def _zip_kind(data: bytes) -> FileType:
    """Distinguish plain ZIP from OOXML by listing names only (no extraction)."""
    try:
        with zipfile.ZipFile(BytesIO(data)) as zf:
            names = zf.namelist()[:2000]
    except (zipfile.BadZipFile, ValueError, OSError):
        return ZIP
    for prefix, ft in _OOXML.items():
        if any(n.startswith(prefix) for n in names):
            return ft
    return ZIP


def _looks_like_text(data: bytes) -> bool:
    sample = data[:4096]
    if not sample:
        return True
    if b"\x00" in sample:
        return False
    try:
        sample.decode("utf-8")
    except UnicodeDecodeError as exc:
        # A multi-byte character may be cut at the sample boundary.
        if exc.start < len(sample) - 4:
            return False
    return True


def identify(data: bytes) -> FileType:
    if data[:4] == b"PK\x03\x04" or data[:4] == b"PK\x05\x06":
        return _zip_kind(data)
    riff = _riff(data)
    if riff:
        return riff
    if data[4:8] == b"ftyp":
        return FileType("video/mp4", "MP4/QuickTime media", "video")
    for offset, magic, ft in _SIGNATURES:
        if data[offset:offset + len(magic)] == magic:
            return ft
    if _looks_like_text(data):
        return TEXT
    return UNKNOWN


DEFAULT_ALLOWED_CATEGORIES = frozenset({"document", "archive", "image", "audio", "text", "unknown"})
