"""Result and parameter types shared across the engine."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class MediaKind(str, Enum):
    IMAGE = "IMAGE"
    AUDIO = "AUDIO"
    VIDEO = "VIDEO"


class ContentType(int, Enum):
    TEXT = 1
    FILE = 2


class Profile(str, Enum):
    MARKED = "marked"
    STEALTH = "stealth"


@dataclass(frozen=True)
class CapacityReport:
    algorithm: str
    width: int
    height: int
    channels_used: list[str]
    bits_per_channel: float
    theoretical_bits: int
    carrier_bytes: int
    overhead_bytes: dict[str, int]
    usable_bytes: int
    payload_bytes: int | None = None
    utilisation_pct: float | None = None
    embedding_rate_bpc: float | None = None
    fits: bool | None = None
    warnings: list[str] = field(default_factory=list)
    media: str = "image"
    sample_rate: int | None = None  # audio only
    duration_s: float | None = None  # audio and video
    frames: int | None = None  # video only
    ecc_nsym: int = 0  # Reed–Solomon parity bytes per codeword (0 = no error correction)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ExtractedPayload:
    content_type: ContentType
    data: bytes
    filename: str | None
    declared_mime: str | None
    sha256: str
    integrity_verified: bool
    compressed: bool
    encrypted: bool
    profile: Profile
    algorithm: str
    ecc_corrections: int = 0  # bytes corrected by Reed–Solomon (preamble + body)
    container_version: int = 1

    @property
    def text(self) -> str:
        if self.content_type is not ContentType.TEXT:
            raise ValueError("payload is not text")
        return self.data.decode("utf-8")
