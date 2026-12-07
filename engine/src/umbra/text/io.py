"""Zero-width text steganography (feature: hide messages in ordinary text).

The cover is any Unicode text. The payload frame (the same container as every other carrier, so
encryption with Argon2id + AES-256-GCM, compression and the integrity hash all apply) is written
as a run of zero-width characters, two bits per character, inserted after the first character.
The visible text is unchanged; copied text keeps the payload only where the platform preserves
zero-width characters (many chat apps and editors do, some strip them).

Carrier model: the media-neutral pipeline sees a bit array of fixed length (``CAPACITY_BYTES``).
Only the bits up to the last 1 are written; loading pads with zeros, which restores the frame's
trailing zero bits, since the frame length comes from its header.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import numpy.typing as npt

from ..core.errors import ResourceLimitExceeded, UnsupportedMedia

ZW = ("​", "‌", "‍", "⁠")  # 00, 01, 10, 11
_ZW_INDEX = {ch: i for i, ch in enumerate(ZW)}
CAPACITY_BYTES = 64 * 1024 + 2048
MAX_COVER_CHARS = 200_000

Bits = npt.NDArray[np.uint8]


@dataclass
class TextQuality:
    hidden_chars: int
    visible_identical: bool = True
    psnr_db: None = None
    max_abs_change: int = 0

    def as_dict(self) -> dict[str, Any]:
        return {"hidden_chars": self.hidden_chars, "visible_identical": self.visible_identical}


@dataclass
class LoadedText:
    text: str
    bits: Bits
    warnings: list[str] = field(default_factory=list)
    format: str = "TXT"
    media: str = "text"

    @property
    def carrier(self) -> Bits:
        return self.bits

    @property
    def channel_names(self) -> list[str]:
        return ["text"]

    def with_carrier(self, bits: Bits) -> LoadedText:
        if bits.shape != self.bits.shape:
            raise ValueError("carrier shape mismatch")
        return LoadedText(self.text, bits, list(self.warnings))

    def dimensions(self) -> dict[str, Any]:
        return {"width": len(self.text), "height": 1, "characters": len(self.text),
                "words": len(self.text.split()),
                "capacity_bytes": CAPACITY_BYTES}

    def quality(self, stego: Bits, with_ssim: bool = True) -> TextQuality:
        return TextQuality(hidden_chars=len(_encode_bits(stego)))


def _encode_bits(bits: Bits) -> str:
    ones = np.flatnonzero(bits)
    if ones.size == 0:
        return ""
    n = int(ones[-1]) + 1
    n += n % 2
    pairs = bits[:n].reshape(-1, 2)
    return "".join(ZW[int(a) * 2 + int(b)] for a, b in pairs)


def load_text(text: str) -> LoadedText:
    if len(text) > MAX_COVER_CHARS:
        raise ResourceLimitExceeded("Cover text is too long", limit=MAX_COVER_CHARS)
    visible = "".join(ch for ch in text if ch not in _ZW_INDEX)
    hidden = [_ZW_INDEX[ch] for ch in text if ch in _ZW_INDEX]
    bits = np.zeros(CAPACITY_BYTES * 8, dtype=np.uint8)
    if len(hidden) * 2 > bits.size:
        raise ResourceLimitExceeded("Too many zero-width characters in the text")
    for i, v in enumerate(hidden):
        bits[2 * i] = v >> 1
        bits[2 * i + 1] = v & 1
    warnings = []
    if hidden:
        warnings.append(f"The text already contains {len(hidden)} zero-width characters.")
    return LoadedText(visible, bits, warnings)


def cover_text(text: str) -> LoadedText:
    """A cover for embedding: any existing zero-width characters are removed first."""
    if not text.strip():
        raise UnsupportedMedia("The cover text is empty")
    loaded = load_text(text)
    loaded.bits[:] = 0
    return loaded


def save_text(obj: LoadedText) -> str:
    run = _encode_bits(obj.bits)
    if not obj.text:
        return run
    return obj.text[0] + run + obj.text[1:]
