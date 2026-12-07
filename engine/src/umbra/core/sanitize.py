"""Filename sanitisation for names read from (or written to) untrusted payloads."""

from __future__ import annotations

import re
import unicodedata

_WINDOWS_RESERVED = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}
_BAD = re.compile(r'[\x00-\x1f\x7f<>:"/\\|?*]')
FALLBACK = "payload.bin"


def sanitize_filename(name: str | None, fallback: str = FALLBACK) -> str:
    """Return a safe basename: no paths, control/bidi chars, reserved names or leading dots."""
    if not name:
        return fallback
    name = unicodedata.normalize("NFC", name)
    # Keep only the final path component for both separator styles.
    name = re.split(r"[/\\]", name)[-1]
    # Drop control, format (incl. bidi overrides such as U+202E) and unassigned code points.
    name = "".join(ch for ch in name if unicodedata.category(ch) not in {"Cc", "Cf", "Cn", "Cs"})
    name = _BAD.sub("_", name).strip().lstrip(".").strip()
    if not name:
        return fallback
    stem = name.split(".")[0].upper()
    if stem in _WINDOWS_RESERVED:
        name = "_" + name
    raw = name.encode("utf-8")
    if len(raw) > 255:
        stem, dot, ext = name.rpartition(".")
        if not dot or len(ext) > 16:
            stem, ext = name, ""
        budget = 255 - len(ext.encode("utf-8")) - (1 if ext else 0)
        stem = stem.encode("utf-8")[:budget].decode("utf-8", "ignore")
        name = f"{stem}.{ext}" if ext else stem
    return name or fallback
