"""High-level embed / extract / capacity pipeline for images.

Embedding:  payload → InnerPayload → [compress] → [encrypt] → [ECC] → frame → bits → algorithm
Extraction: algorithm → preamble → body → [ECC] → [decrypt] → InnerPayload → [decompress] → verify
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

from .core import container as c
from .core.bits import bits_to_bytes, bytes_to_bits
from .core.errors import (
    AlgorithmMismatch,
    CapacityExceeded,
    HeaderCorrupt,
    IntegrityMismatch,
    NoPayloadFound,
    UnsupportedVersion,
)
from .core.sanitize import sanitize_filename
from .core.types import CapacityReport, ContentType, ExtractedPayload, Profile
from .image.algorithms import ImageAlgorithm, get_algorithm, get_algorithm_by_code, list_algorithms
from .image.algorithms.base import Pixels
from .image.io import LoadedImage
from .metrics.image import ImageQuality, compare_images

DEFAULT_ALGORITHM = "image.lsb.sequential.v1"

TLV_HEADER = 3
INNER_BASE_OVERHEAD = c.INNER_FIXED_LEN + (TLV_HEADER + 8) + (TLV_HEADER + 32)


@dataclass(frozen=True)
class Payload:
    """Something to hide: text or a file."""

    content_type: ContentType
    data: bytes
    filename: str | None = None
    declared_mime: str | None = None

    @classmethod
    def from_text(cls, text: str) -> Payload:
        return cls(ContentType.TEXT, text.encode("utf-8"))

    @classmethod
    def from_file(cls, data: bytes, filename: str | None, declared_mime: str | None = None
                  ) -> Payload:
        return cls(ContentType.FILE, data, sanitize_filename(filename), declared_mime)

    def metadata_overhead(self) -> int:
        n = INNER_BASE_OVERHEAD
        if self.filename is not None:
            n += TLV_HEADER + len(self.filename.encode("utf-8"))
        if self.declared_mime is not None:
            n += TLV_HEADER + len(self.declared_mime.encode("ascii", "replace")[:127])
        return n


@dataclass
class EmbedResult:
    stego: LoadedImage
    algorithm: str
    capacity: CapacityReport
    quality: ImageQuality
    frame_bytes: int
    payload_sha256: str
    compressed: bool
    encrypted: bool
    profile: Profile
    warnings: list[str] = field(default_factory=list)


def _overheads(payload_meta: int, encrypted: bool) -> dict[str, int]:
    return {
        "container": c.preamble_length(encrypted) - (c.CRYPTO_BLOCK_LEN if encrypted else 0),
        "crypto": (c.CRYPTO_BLOCK_LEN + c.GCM_TAG_LEN) if encrypted else 0,
        "inner": payload_meta,
        "ecc": 0,
    }


def capacity_report(
    image: LoadedImage,
    algorithm_id: str = DEFAULT_ALGORITHM,
    payload: Payload | None = None,
    *,
    encrypted: bool = False,
    stored_payload_bytes: int | None = None,
) -> CapacityReport:
    """Capacity of ``image`` under ``algorithm_id`` and, optionally, fit of ``payload``.

    ``stored_payload_bytes`` overrides the payload size (e.g. after compression).
    """
    algo = get_algorithm(algorithm_id)
    bits = algo.capacity_bits(image.pixels)
    carrier_bytes = bits // 8
    meta = payload.metadata_overhead() if payload else INNER_BASE_OVERHEAD
    overhead = _overheads(meta, encrypted)
    usable = max(0, carrier_bytes - sum(overhead.values()))
    payload_bytes = None
    util = rate = None
    fits = None
    if payload is not None:
        payload_bytes = (
            stored_payload_bytes if stored_payload_bytes is not None else len(payload.data)
        )
        frame = payload_bytes + sum(overhead.values())
        util = round(100.0 * payload_bytes / usable, 4) if usable else float("inf")
        rate = round(frame * 8 / max(1, image.pixels.size), 6)
        fits = frame <= carrier_bytes
    return CapacityReport(
        algorithm=algo.id,
        width=image.width,
        height=image.height,
        channels_used=image.channel_names,
        bits_per_channel=round(bits / image.pixels.size, 6) if image.pixels.size else 0,
        theoretical_bits=int(bits),
        carrier_bytes=int(carrier_bytes),
        overhead_bytes=overhead,
        usable_bytes=int(usable),
        payload_bytes=payload_bytes,
        utilisation_pct=util,
        embedding_rate_bpc=rate,
        fits=fits,
        warnings=list(image.warnings),
    )


def _build_inner(payload: Payload) -> c.InnerPayload:
    return c.InnerPayload(
        content_type=int(payload.content_type),
        compression=c.Compression.NONE,
        data=payload.data,
        original_size=len(payload.data),
        sha256=hashlib.sha256(payload.data).digest(),
        filename=payload.filename,
        declared_mime=payload.declared_mime,
    )


def embed(
    cover: LoadedImage,
    payload: Payload,
    algorithm_id: str = DEFAULT_ALGORITHM,
    *,
    with_ssim: bool = True,
) -> EmbedResult:
    """Hide ``payload`` in ``cover``. The cover object is not modified."""
    algo = get_algorithm(algorithm_id)
    inner = _build_inner(payload)
    body = inner.encode()
    header = c.Header(flags=c.Flag(0), algo_code=algo.code, body_len=len(body))
    frame = c.build_frame(header, body)
    report = capacity_report(cover, algorithm_id, payload)
    frame_bits = len(frame) * 8
    cap_bits = algo.capacity_bits(cover.pixels)
    if frame_bits > cap_bits:
        raise CapacityExceeded(needed_bytes=len(frame), capacity_bytes=cap_bits // 8)
    stego_pixels = algo.embed_bits(cover.pixels, bytes_to_bits(frame))
    stego = cover.with_pixels(stego_pixels)
    quality = compare_images(cover.pixels, stego_pixels, with_ssim=with_ssim)
    return EmbedResult(
        stego=stego,
        algorithm=algo.id,
        capacity=report,
        quality=quality,
        frame_bytes=len(frame),
        payload_sha256=hashlib.sha256(payload.data).hexdigest(),
        compressed=False,
        encrypted=False,
        profile=Profile.MARKED,
        warnings=list(cover.warnings),
    )


def _read_bytes(algo: ImageAlgorithm, pixels: Pixels, n: int, key: bytes | None = None
                ) -> bytes:
    return bits_to_bytes(algo.extract_bits(pixels, n * 8, key))


def detect_marked_algorithm(image: LoadedImage) -> ImageAlgorithm | None:
    """Find a registered algorithm whose public slots hold a valid marked header."""
    for algo in list_algorithms():
        if algo.capacity_bits(image.pixels) < c.FIXED_HEADER_LEN * 8:
            continue
        try:
            header, _ = c.parse_fixed_header(_read_bytes(algo, image.pixels, c.FIXED_HEADER_LEN))
        except (NoPayloadFound, HeaderCorrupt, UnsupportedVersion):
            continue
        if header.algo_code == algo.code:
            return algo
    return None


def extract(
    stego: LoadedImage,
    algorithm_id: str | None = None,
    *,
    limits: c.DecoderLimits | None = None,
) -> ExtractedPayload:
    """Recover a payload. With ``algorithm_id=None`` the algorithm is auto-detected."""
    limits = limits or c.DecoderLimits()
    if algorithm_id is None:
        found = detect_marked_algorithm(stego)
        if found is None:
            raise NoPayloadFound()
        algo = found
    else:
        algo = get_algorithm(algorithm_id)
    cap_bytes = algo.capacity_bits(stego.pixels) // 8
    fixed, plen = c.parse_fixed_header(_read_bytes(algo, stego.pixels, c.FIXED_HEADER_LEN))
    if fixed.algo_code != algo.code:
        other = get_algorithm_by_code(fixed.algo_code)
        raise AlgorithmMismatch(embedded_with=other.id if other else fixed.algo_code)
    if plen + fixed.body_len > cap_bytes:
        raise HeaderCorrupt("Declared payload length exceeds the carrier capacity")
    if fixed.body_len > limits.max_payload_bytes + 4096:
        raise HeaderCorrupt("Declared payload length exceeds the limit")
    frame = _read_bytes(algo, stego.pixels, plen + fixed.body_len)
    header, body_crc = c.parse_preamble(frame, limits)
    body = frame[plen:]
    c.check_body(body, body_crc)
    if header.encrypted:
        from .core.errors import PasswordRequired

        raise PasswordRequired()
    inner = c.InnerPayload.decode(body, limits)
    return _finish(inner, header, algo, Profile.MARKED)


def _finish(inner: c.InnerPayload, header: c.Header, algo: ImageAlgorithm, profile: Profile
            ) -> ExtractedPayload:
    data = inner.data
    digest = hashlib.sha256(data).digest()
    if digest != inner.sha256:
        raise IntegrityMismatch()
    return ExtractedPayload(
        content_type=ContentType(inner.content_type),
        data=data,
        filename=sanitize_filename(inner.filename) if inner.filename is not None else None,
        declared_mime=inner.declared_mime,
        sha256=digest.hex(),
        integrity_verified=True,
        compressed=False,
        encrypted=header.encrypted,
        profile=profile,
        algorithm=algo.id,
    )
