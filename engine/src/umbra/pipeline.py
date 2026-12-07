"""High-level embed / extract / capacity pipeline for images.

Embedding:  payload → InnerPayload → [compress] → [encrypt] → [ECC] → frame → bits → algorithm
Extraction: algorithm → preamble → body → [ECC] → [decrypt] → InnerPayload → [decompress] → verify

Profiles (spec 04 §2):
- ``marked``: plaintext magic + header; password optional.
- ``stealth``: no plaintext structure; password required. Every failure is
  reported as ``NO_PAYLOAD_OR_WRONG_PASSWORD``.
"""

from __future__ import annotations

import dataclasses
import hashlib
import os
import struct
import zlib
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from .codec import ecc as ecc_codec
from .codec.compression import decompress, maybe_compress
from .core import container as c
from .core.algorithm import PUBLIC_PREFIX_SLOTS, Carrier, CarrierAlgorithm
from .core.bits import bits_to_bytes, bytes_to_bits
from .core.errors import (
    AlgorithmMismatch,
    AuthenticationFailed,
    CapacityExceeded,
    HeaderCorrupt,
    IntegrityMismatch,
    InvalidParameter,
    NoPayloadFound,
    NoPayloadOrWrongPassword,
    PasswordRequired,
    PayloadCorrupt,
    ResourceLimitExceeded,
    UmbraError,
    UnsupportedMedia,
    UnsupportedVersion,
)
from .core.registry import get_algorithm, get_algorithm_by_code, list_algorithms
from .core.sanitize import sanitize_filename
from .core.types import CapacityReport, ContentType, ExtractedPayload, Profile
from .crypto import aead
from .crypto.kdf import DEFAULT_PARAMS, SALT_LEN, derive_master_key
from .crypto.keys import DerivedKeys, derive_keys
from .forensics.filetype import DEFAULT_ALLOWED_CATEGORIES, FileType, identify


class CarrierMedia(Protocol):
    """What the pipeline needs from a loaded cover: images and audio both provide it."""

    media: str
    warnings: list[str]

    @property
    def carrier(self) -> Carrier: ...

    @property
    def channel_names(self) -> list[str]: ...

    def with_carrier(self, carrier: Carrier) -> Any: ...

    def dimensions(self) -> dict[str, Any]: ...

    def quality(self, stego: Carrier, with_ssim: bool = True) -> Any: ...


DEFAULT_ALGORITHM = "image.lsb.sequential.v1"

TLV_HEADER = 3
INNER_BASE_OVERHEAD = c.INNER_FIXED_LEN + (TLV_HEADER + 8) + (TLV_HEADER + 32)

STEALTH_KDF_V1 = c.KdfParams(m_kib=65536, t=3, p=4)
STEALTH_AAD_LABEL = b"umbra/stealth/v1"
STEALTH_PREFIX_LEN = SALT_LEN + 4 + aead.NONCE_LEN  # salt ‖ len_masked ‖ nonce

RandomBytes = Callable[[int], bytes]

assert c.preamble_length(True) * 8 <= PUBLIC_PREFIX_SLOTS
assert STEALTH_PREFIX_LEN * 8 <= PUBLIC_PREFIX_SLOTS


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
    stego: Any  # LoadedImage | LoadedAudio
    algorithm: str
    capacity: CapacityReport
    quality: Any  # ImageQuality | AudioQuality
    frame_bytes: int
    payload_sha256: str
    compressed: bool
    encrypted: bool
    profile: Profile
    warnings: list[str] = field(default_factory=list)
    ecc_nsym: int = 0


DEFAULT_MAX_PAYLOAD_BYTES = 16 * 1024 * 1024


def validate_payload(
    payload: Payload,
    *,
    max_bytes: int = DEFAULT_MAX_PAYLOAD_BYTES,
    allowed_categories: frozenset[str] = DEFAULT_ALLOWED_CATEGORIES,
) -> FileType:
    """Apply the payload policy (FR-IMG-07): size cap and content-detected type allow-list.

    Returns the detected type. Extensions and declared MIME types are ignored.
    """
    if len(payload.data) > max_bytes:
        raise ResourceLimitExceeded("Payload exceeds the maximum allowed size",
                                    size=len(payload.data), limit=max_bytes)
    ft = identify(payload.data)
    if payload.content_type is ContentType.FILE and ft.category not in allowed_categories:
        raise UnsupportedMedia("This file type may not be hidden", category=ft.category)
    return ft


def max_message_len(avail: int, nsym: int) -> int:
    """Largest pre-ECC length whose RS encoding fits in ``avail`` bytes."""
    if nsym == 0:
        return max(0, avail)
    full, rest = divmod(max(0, avail), ecc_codec.MAX_CODEWORD)
    return full * (ecc_codec.MAX_CODEWORD - nsym) + max(0, rest - nsym)


def _overheads(payload_meta: int, encrypted: bool, profile: Profile, nsym: int = 0,
               carrier_bytes: int = 0, stored: int | None = None) -> dict[str, int]:
    if nsym:
        crypto = aead.TAG_LEN if encrypted else 0
        if stored is not None:
            msg = stored + payload_meta + crypto
            ecc = ecc_codec.encoded_length(msg, nsym) - msg
        else:
            avail = max(0, carrier_bytes - c.V2_PREAMBLE_LEN)
            ecc = avail - max_message_len(avail, nsym)
        return {"container": c.V2_PREAMBLE_LEN, "crypto": crypto, "inner": payload_meta,
                "ecc": ecc}
    if profile is Profile.STEALTH:
        return {"container": 4, "crypto": SALT_LEN + aead.NONCE_LEN + aead.TAG_LEN,
                "inner": payload_meta, "ecc": 0}
    return {
        "container": c.FIXED_HEADER_LEN + c.BODY_CRC_LEN,
        "crypto": (c.CRYPTO_BLOCK_LEN + c.GCM_TAG_LEN) if encrypted else 0,
        "inner": payload_meta,
        "ecc": 0,
    }


def capacity_report(
    image: CarrierMedia,
    algorithm_id: str = DEFAULT_ALGORITHM,
    payload: Payload | None = None,
    *,
    encrypted: bool = False,
    profile: Profile = Profile.MARKED,
    stored_payload_bytes: int | None = None,
    ecc: str | int | None = None,
) -> CapacityReport:
    """Capacity of ``image`` under ``algorithm_id`` and, optionally, fit of ``payload``.

    ``stored_payload_bytes`` overrides the payload size (e.g. after compression).
    ``ecc`` (level name or parity bytes) reserves Reed–Solomon overhead (container v2).
    """
    algo = get_algorithm(algorithm_id, image.media)
    nsym = ecc_codec.nsym_for(ecc)
    if nsym:
        _check_ecc_allowed(algo, profile)
    bits = algo.capacity_bits(image.carrier)
    carrier_bytes = bits // 8
    meta = payload.metadata_overhead() if payload else INNER_BASE_OVERHEAD
    stored = None
    if payload is not None and nsym:
        stored = stored_payload_bytes if stored_payload_bytes is not None else len(payload.data)
    overhead = _overheads(meta, encrypted or profile is Profile.STEALTH, profile, nsym,
                          carrier_bytes, stored)
    usable = max(0, carrier_bytes - sum(overhead.values()))
    payload_bytes = None
    util = rate = None
    fits = None
    if payload is not None:
        payload_bytes = (
            stored_payload_bytes if stored_payload_bytes is not None else len(payload.data)
        )
        frame = payload_bytes + sum(overhead.values())
        util = round(100.0 * payload_bytes / usable, 4) if usable else None  # JSON-safe
        rate = round(frame * 8 / max(1, image.carrier.size), 6)
        fits = frame <= carrier_bytes
    warnings = list(image.warnings)
    if algo.keyed and not encrypted and profile is Profile.MARKED:
        warnings.append("This algorithm requires a password; capacity assumes encryption.")
    dims = image.dimensions()
    return CapacityReport(
        algorithm=algo.id,
        width=int(dims["width"]),
        height=int(dims["height"]),
        channels_used=image.channel_names,
        bits_per_channel=round(bits / image.carrier.size, 6) if image.carrier.size else 0,
        theoretical_bits=int(bits),
        carrier_bytes=int(carrier_bytes),
        overhead_bytes=overhead,
        usable_bytes=int(usable),
        payload_bytes=payload_bytes,
        utilisation_pct=util,
        embedding_rate_bpc=rate,
        fits=fits,
        warnings=warnings,
        media=image.media,
        sample_rate=dims.get("sample_rate"),
        duration_s=dims.get("duration_s"),
        frames=dims.get("frames") if image.media == "video" else None,
        ecc_nsym=nsym,
    )


def _check_ecc_allowed(algo: CarrierAlgorithm, profile: Profile) -> None:
    if profile is Profile.STEALTH:
        raise InvalidParameter("Error correction is available with the marked profile only")
    if algo.keyed:
        raise InvalidParameter("Error correction is not available for keyed algorithms: the "
                               "robust header does not fit in the key-independent prefix")


def _keys(password: str, salt: bytes, params: c.KdfParams, limits: c.DecoderLimits | None = None
          ) -> DerivedKeys:
    return derive_keys(derive_master_key(password, salt, params, limits))


def build_frame(
    payload: Payload,
    algo: CarrierAlgorithm,
    *,
    password: str | None = None,
    profile: Profile = Profile.MARKED,
    compress: bool = True,
    kdf_params: c.KdfParams | None = None,
    random_bytes: RandomBytes = os.urandom,
    ecc: str | int | None = None,
) -> tuple[bytes, DerivedKeys | None, bool]:
    """Build the complete carrier frame. Returns (frame, keys, compressed)."""
    nsym = ecc_codec.nsym_for(ecc)
    if nsym:
        _check_ecc_allowed(algo, profile)
    if profile is Profile.STEALTH and not password:
        raise InvalidParameter("The stealth profile requires a password")
    if algo.keyed and not password:
        raise InvalidParameter("This algorithm requires a password")
    stored, method = maybe_compress(payload.data, compress)
    inner = c.InnerPayload(
        content_type=int(payload.content_type),
        compression=method,
        data=stored,
        original_size=len(payload.data),
        sha256=hashlib.sha256(payload.data).digest(),
        filename=payload.filename,
        declared_mime=payload.declared_mime,
    ).encode()
    compressed = method != c.Compression.NONE

    if nsym:
        return _build_v2(inner, algo, nsym, compressed, password, kdf_params,
                         random_bytes), None, compressed
    if not password:
        flags = c.Flag.COMPRESSED if compressed else c.Flag(0)
        header = c.Header(flags=flags, algo_code=algo.code, body_len=len(inner))
        return c.build_frame(header, inner), None, compressed

    salt = random_bytes(SALT_LEN)
    nonce = random_bytes(aead.NONCE_LEN)
    if profile is Profile.STEALTH:
        keys = _keys(password, salt, STEALTH_KDF_V1)
        ct_len = len(inner) + aead.TAG_LEN
        len_masked = struct.pack(">I", ct_len ^ int.from_bytes(keys.len_mask, "big"))
        aad = salt + len_masked + nonce + STEALTH_AAD_LABEL
        ct = aead.seal(keys.enc, nonce, inner, aad)
        return salt + len_masked + nonce + ct, keys, compressed

    params = kdf_params or DEFAULT_PARAMS
    keys = _keys(password, salt, params)
    flags = c.Flag.ENCRYPTED
    if compressed:
        flags |= c.Flag.COMPRESSED
    if algo.keyed:
        flags |= c.Flag.KEYED_POSITIONS
    header = c.Header(
        flags=flags, algo_code=algo.code, body_len=len(inner) + aead.TAG_LEN,
        kdf_id=c.KdfId.ARGON2ID, aead_id=c.AeadId.AES_256_GCM, kdf=params, salt=salt, nonce=nonce,
    )
    body = aead.seal(keys.enc, nonce, inner, header.header_bytes())
    return c.build_frame(header, body), keys, compressed


def _build_v2(inner: bytes, algo: CarrierAlgorithm, nsym: int, compressed: bool,
              password: str | None, kdf_params: c.KdfParams | None,
              random_bytes: RandomBytes) -> bytes:
    """Container v2: robust preamble ‖ RS-encoded, interleaved body (spec 04 §8)."""
    flags = c.Flag.ECC | (c.Flag.COMPRESSED if compressed else c.Flag(0))
    if not password:
        h = c.RobustHeader(flags, algo.code, nsym, ecc_codec.encoded_length(len(inner), nsym),
                           len(inner), zlib.crc32(inner))
        return c.encode_robust_preamble(h) + ecc_codec.encode(inner, nsym)
    salt, nonce = random_bytes(SALT_LEN), random_bytes(aead.NONCE_LEN)
    params = kdf_params or DEFAULT_PARAMS
    keys = _keys(password, salt, params)
    msg_len = len(inner) + aead.TAG_LEN
    h = c.RobustHeader(flags | c.Flag.ENCRYPTED, algo.code, nsym,
                       ecc_codec.encoded_length(msg_len, nsym), msg_len, 0, params, salt, nonce)
    body = aead.seal(keys.enc, nonce, inner, h.aad())
    h = dataclasses.replace(h, body_crc=zlib.crc32(body))
    return c.encode_robust_preamble(h) + ecc_codec.encode(body, nsym)


def embed(
    cover: CarrierMedia,
    payload: Payload,
    algorithm_id: str = DEFAULT_ALGORITHM,
    *,
    password: str | None = None,
    profile: Profile = Profile.MARKED,
    compress: bool = True,
    kdf_params: c.KdfParams | None = None,
    with_ssim: bool = True,
    random_bytes: RandomBytes = os.urandom,
    ecc: str | int | None = None,
) -> EmbedResult:
    """Hide ``payload`` in ``cover``. The cover object is never modified.

    ``ecc`` ("low" | "medium" | "high" or 16/32/64 parity bytes) selects container v2
    with Reed–Solomon error correction (marked profile, non-keyed algorithms).
    """
    algo = get_algorithm(algorithm_id, cover.media)
    nsym = ecc_codec.nsym_for(ecc)
    frame, keys, compressed = build_frame(
        payload, algo, password=password, profile=profile, compress=compress,
        kdf_params=kdf_params, random_bytes=random_bytes, ecc=nsym,
    )
    meta = payload.metadata_overhead()
    if nsym:
        encoded = len(frame) - c.V2_PREAMBLE_LEN
        msg = encoded - nsym * -(-encoded // ecc_codec.MAX_CODEWORD)  # minus parity per codeword
        stored_len = msg - meta - (aead.TAG_LEN if password else 0)
    else:
        stored_len = len(frame) - sum(_overheads(meta, bool(password), profile).values())
    report = capacity_report(cover, algorithm_id, payload, encrypted=bool(password),
                             profile=profile, stored_payload_bytes=stored_len, ecc=nsym)
    cap_bits = algo.capacity_bits(cover.carrier)
    if len(frame) * 8 > cap_bits:
        raise CapacityExceeded(needed_bytes=len(frame), capacity_bytes=cap_bits // 8)
    stego_carrier = algo.embed_bits(cover.carrier, bytes_to_bits(frame),
                                    keys.perm if (keys and algo.keyed) else None)
    stego = cover.with_carrier(stego_carrier)
    quality = cover.quality(stego_carrier, with_ssim=with_ssim)
    return EmbedResult(
        stego=stego,
        algorithm=algo.id,
        capacity=report,
        quality=quality,
        frame_bytes=len(frame),
        payload_sha256=hashlib.sha256(payload.data).hexdigest(),
        compressed=compressed,
        encrypted=bool(password),
        profile=profile,
        warnings=list(cover.warnings),
        ecc_nsym=nsym,
    )


def _read_bytes(algo: CarrierAlgorithm, pixels: Carrier, n: int, key: bytes | None = None) -> bytes:
    return bits_to_bytes(algo.extract_bits(pixels, n * 8, key))


def detect_marked_algorithm(image: CarrierMedia) -> CarrierAlgorithm | None:
    """Find a registered algorithm whose public slots hold a valid marked header."""
    for algo in list_algorithms(image.media):
        if algo.capacity_bits(image.carrier) < c.FIXED_HEADER_LEN * 8:
            continue
        try:
            header, _ = c.parse_fixed_header(_read_bytes(algo, image.carrier, c.FIXED_HEADER_LEN))
        except (NoPayloadFound, HeaderCorrupt, UnsupportedVersion):
            continue
        if header.algo_code == algo.code:
            return algo
    return None


def extract(
    stego: CarrierMedia,
    algorithm_id: str | None = None,
    *,
    password: str | None = None,
    profile: Profile | None = None,
    limits: c.DecoderLimits | None = None,
) -> ExtractedPayload:
    """Recover a payload.

    ``algorithm_id=None`` auto-detects (marked) or tries every algorithm (stealth).
    ``profile=None`` tries ``marked`` first and, if no marker is found and a
    password was given, ``stealth``.
    """
    limits = limits or c.DecoderLimits()
    if profile is Profile.STEALTH:
        return _extract_stealth(stego, algorithm_id, password, limits)
    try:
        return _extract_marked(stego, algorithm_id, password, limits)
    except NoPayloadFound:
        if profile is None and password:
            return _extract_stealth(stego, algorithm_id, password, limits)
        raise


def detect_robust(stego: CarrierMedia, algos: list[CarrierAlgorithm] | None = None
                  ) -> tuple[CarrierAlgorithm, c.RobustHeader, int] | None:
    """Find a non-keyed algorithm whose first slots hold a decodable v2 robust preamble."""
    for algo in algos if algos is not None else list_algorithms(stego.media):
        if algo.keyed or algo.capacity_bits(stego.carrier) < c.V2_PREAMBLE_LEN * 8:
            continue
        try:
            h, fixed = c.decode_robust_preamble(
                _read_bytes(algo, stego.carrier, c.V2_PREAMBLE_LEN), c.DecoderLimits())
        except UmbraError:
            continue
        if h.algo_code == algo.code:
            return algo, h, fixed
    return None


def _extract_marked(stego: CarrierMedia, algorithm_id: str | None, password: str | None,
                    limits: c.DecoderLimits) -> ExtractedPayload:
    if algorithm_id is None:
        found = detect_marked_algorithm(stego)
        if found is None:
            robust = detect_robust(stego)
            if robust is None:
                raise NoPayloadFound()
            return _extract_v2(stego, *robust, password, limits)
        algo = found
    else:
        algo = get_algorithm(algorithm_id, stego.media)
        try:
            c.parse_fixed_header(_read_bytes(algo, stego.carrier, c.FIXED_HEADER_LEN))
        except (NoPayloadFound, HeaderCorrupt, UnsupportedVersion):
            robust = detect_robust(stego, [algo])
            if robust is None and not algo.keyed:
                other = detect_robust(stego)
                if other is not None:
                    raise AlgorithmMismatch(embedded_with=other[0].id) from None
            if robust is not None:
                return _extract_v2(stego, *robust, password, limits)
    cap_bytes = algo.capacity_bits(stego.carrier) // 8
    if cap_bytes < c.FIXED_HEADER_LEN:
        raise NoPayloadFound()
    fixed, plen = c.parse_fixed_header(_read_bytes(algo, stego.carrier, c.FIXED_HEADER_LEN))
    if fixed.algo_code != algo.code:
        embedded = get_algorithm_by_code(fixed.algo_code)
        raise AlgorithmMismatch(embedded_with=embedded.id if embedded else fixed.algo_code)
    if plen + fixed.body_len > cap_bytes:
        raise HeaderCorrupt("Declared payload length exceeds the carrier capacity")
    if fixed.body_len > limits.max_payload_bytes + 4096:
        raise HeaderCorrupt("Declared payload length exceeds the limit")
    if bool(fixed.flags & c.Flag.KEYED_POSITIONS) and not fixed.encrypted:
        raise HeaderCorrupt("Keyed positions require encryption")
    header, body_crc = c.parse_preamble(_read_bytes(algo, stego.carrier, plen), limits)

    keys: DerivedKeys | None = None
    if header.encrypted:
        if not password:
            raise PasswordRequired()
        assert header.salt is not None and header.kdf is not None and header.nonce is not None
        keys = _keys(password, header.salt, header.kdf, limits)
    frame = _read_bytes(algo, stego.carrier, plen + header.body_len,
                        keys.perm if (keys and algo.keyed) else None)
    body = frame[plen:]
    try:
        c.check_body(body, body_crc)
    except PayloadCorrupt:
        if keys is not None and algo.keyed:
            # Keyed positions: a wrong password reads the wrong slots, which is
            # indistinguishable from corruption. Report it as authentication failure.
            raise AuthenticationFailed() from None
        raise
    if keys is not None:
        assert header.nonce is not None
        body = aead.open_(keys.enc, header.nonce, body, header.header_bytes())
    inner = c.InnerPayload.decode(body, limits)
    return _finish(inner, header.encrypted, algo, Profile.MARKED, limits)


def _extract_v2(stego: CarrierMedia, algo: CarrierAlgorithm, h: c.RobustHeader,
                header_fixed: int, password: str | None, limits: c.DecoderLimits
                ) -> ExtractedPayload:
    cap_bytes = algo.capacity_bits(stego.carrier) // 8
    if c.V2_PREAMBLE_LEN + h.body_len > cap_bytes:
        raise HeaderCorrupt("Declared payload length exceeds the carrier capacity")
    keys: DerivedKeys | None = None
    if h.encrypted:
        if not password:
            raise PasswordRequired()
        assert h.salt is not None and h.kdf is not None
        keys = _keys(password, h.salt, h.kdf, limits)
    frame = _read_bytes(algo, stego.carrier, c.V2_PREAMBLE_LEN + h.body_len)
    decoded = ecc_codec.decode(frame[c.V2_PREAMBLE_LEN:], h.message_len, h.nsym)
    body = decoded.message
    if zlib.crc32(body) != h.body_crc:
        raise PayloadCorrupt()
    if keys is not None:
        assert h.nonce is not None
        body = aead.open_(keys.enc, h.nonce, body, h.aad())
    inner = c.InnerPayload.decode(body, limits)
    out = _finish(inner, h.encrypted, algo, Profile.MARKED, limits)
    return dataclasses.replace(out, ecc_corrections=header_fixed + decoded.corrected_bytes,
                               container_version=c.CONTAINER_V2)


def _extract_stealth(stego: CarrierMedia, algorithm_id: str | None, password: str | None,
                     limits: c.DecoderLimits) -> ExtractedPayload:
    if not password:
        raise PasswordRequired()
    if algorithm_id:
        algos = [get_algorithm(algorithm_id, stego.media)]
    else:
        seen: set[str] = set()
        algos = []
        for a in list_algorithms(stego.media):
            if a.family not in seen:  # identical extractors: try once
                seen.add(a.family)
                algos.append(a)
    key_cache: dict[bytes, DerivedKeys] = {}
    for algo in algos:
        try:
            return _try_stealth(stego, algo, password, limits, key_cache)
        except UmbraError:
            continue
    raise NoPayloadOrWrongPassword()


def _try_stealth(stego: CarrierMedia, algo: CarrierAlgorithm, password: str,
                 limits: c.DecoderLimits, key_cache: dict[bytes, DerivedKeys]
                 ) -> ExtractedPayload:
    cap_bytes = algo.capacity_bits(stego.carrier) // 8
    if cap_bytes < STEALTH_PREFIX_LEN + aead.TAG_LEN + c.INNER_FIXED_LEN:
        raise NoPayloadOrWrongPassword()
    prefix = _read_bytes(algo, stego.carrier, STEALTH_PREFIX_LEN)
    salt, len_masked, nonce = prefix[:16], prefix[16:20], prefix[20:32]
    keys = key_cache.get(salt)
    if keys is None:
        keys = _keys(password, salt, STEALTH_KDF_V1, limits)
        key_cache[salt] = keys
    ct_len = struct.unpack(">I", len_masked)[0] ^ int.from_bytes(keys.len_mask, "big")
    if not (aead.TAG_LEN + c.INNER_FIXED_LEN <= ct_len <= cap_bytes - STEALTH_PREFIX_LEN):
        raise NoPayloadOrWrongPassword()
    if ct_len > limits.max_payload_bytes + 4096:
        raise NoPayloadOrWrongPassword()
    frame = _read_bytes(algo, stego.carrier, STEALTH_PREFIX_LEN + ct_len,
                        keys.perm if algo.keyed else None)
    aad = salt + len_masked + nonce + STEALTH_AAD_LABEL
    inner_bytes = aead.open_(keys.enc, nonce, frame[STEALTH_PREFIX_LEN:], aad)
    inner = c.InnerPayload.decode(inner_bytes, limits)
    return _finish(inner, True, algo, Profile.STEALTH, limits)


def _finish(inner: c.InnerPayload, encrypted: bool, algo: CarrierAlgorithm, profile: Profile,
            limits: c.DecoderLimits) -> ExtractedPayload:
    data = decompress(inner.data, inner.compression, inner.original_size,
                      limits.max_payload_bytes)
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
        compressed=inner.compression != c.Compression.NONE,
        encrypted=encrypted,
        profile=profile,
        algorithm=algo.id,
    )
