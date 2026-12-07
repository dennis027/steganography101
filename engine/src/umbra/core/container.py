"""Payload container encoding and decoding (docs/phase-0/04-payload-container-spec.md).

This module only deals with *bytes*: it knows nothing about carriers, encryption
algorithms or compression implementations. All length fields read from untrusted
input are validated against the remaining buffer and against configured limits.
"""

from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass, field
from enum import IntEnum, IntFlag

from .errors import (
    HeaderCorrupt,
    InvalidParameter,
    NoPayloadFound,
    PayloadCorrupt,
    ResourceLimitExceeded,
    UnsupportedVersion,
)

MAGIC = b"UMBR"
CONTAINER_VERSION = 1
INNER_VERSION = 1

FIXED_HEADER_LEN = 20
CRYPTO_BLOCK_LEN = 34
BODY_CRC_LEN = 4
GCM_TAG_LEN = 16
INNER_FIXED_LEN = 1 + 1 + 1 + 2 + 4  # version, content type, compression, meta_len, data_len

_FIXED = struct.Struct(">4sBBHBBBBI")  # magic..body_len (16 bytes) + crc32 (4) appended
_CRYPTO = struct.Struct(">IBB16s12s")


class Flag(IntFlag):
    COMPRESSED = 0x01
    ENCRYPTED = 0x02
    ECC = 0x04
    KEYED_POSITIONS = 0x08


RESERVED_FLAG_MASK = 0xF0


class KdfId(IntEnum):
    NONE = 0
    ARGON2ID = 1


class AeadId(IntEnum):
    NONE = 0
    AES_256_GCM = 1


class EccId(IntEnum):
    NONE = 0
    REED_SOLOMON = 1
    HAMMING_7_4 = 2


class Compression(IntEnum):
    NONE = 0
    ZLIB = 1


@dataclass(frozen=True)
class KdfParams:
    m_kib: int = 65536
    t: int = 3
    p: int = 4


@dataclass(frozen=True)
class DecoderLimits:
    """Upper bounds applied to every field read from untrusted input (spec §6)."""

    max_payload_bytes: int = 64 * 1024 * 1024
    max_meta_len: int = 4096
    kdf_m_kib_min: int = 8192
    kdf_m_kib_max: int = 262144
    kdf_t_max: int = 10
    kdf_p_max: int = 8


@dataclass(frozen=True)
class Header:
    flags: Flag
    algo_code: int
    body_len: int
    kdf_id: KdfId = KdfId.NONE
    aead_id: AeadId = AeadId.NONE
    ecc_id: EccId = EccId.NONE
    ecc_param: int = 0
    kdf: KdfParams | None = None
    salt: bytes | None = None
    nonce: bytes | None = None
    version: int = CONTAINER_VERSION

    @property
    def encrypted(self) -> bool:
        return bool(self.flags & Flag.ENCRYPTED)

    @property
    def preamble_len(self) -> int:
        return preamble_length(self.kdf_id != KdfId.NONE)

    def header_bytes(self) -> bytes:
        """Fixed header + crypto block (this is the AEAD associated data)."""
        fixed = _FIXED.pack(MAGIC, self.version, int(self.flags), self.algo_code,
                            int(self.kdf_id), int(self.aead_id), int(self.ecc_id),
                            self.ecc_param, self.body_len)
        out = fixed + struct.pack(">I", zlib.crc32(fixed))
        if self.kdf_id != KdfId.NONE:
            if self.kdf is None or self.salt is None or self.nonce is None:
                raise InvalidParameter("Crypto block requires KDF params, salt and nonce")
            out += _CRYPTO.pack(self.kdf.m_kib, self.kdf.t, self.kdf.p, self.salt, self.nonce)
        return out


def preamble_length(has_crypto: bool) -> int:
    return FIXED_HEADER_LEN + (CRYPTO_BLOCK_LEN if has_crypto else 0) + BODY_CRC_LEN


def build_frame(header: Header, body: bytes) -> bytes:
    """Header ‖ crypto block ‖ body CRC ‖ body."""
    if header.body_len != len(body):
        raise InvalidParameter("body_len does not match body")
    return header.header_bytes() + struct.pack(">I", zlib.crc32(body)) + body


def parse_fixed_header(buf: bytes) -> tuple[Header, int]:
    """Parse the 20-byte fixed header. Returns (partial header, preamble length).

    The partial header has no crypto fields yet; call :func:`parse_preamble`
    once ``preamble length`` bytes are available.
    """
    if len(buf) < FIXED_HEADER_LEN:
        raise NoPayloadFound("Carrier too small to contain a payload")
    (magic, version, flags, algo_code, kdf_id, aead_id, ecc_id, ecc_param,
     body_len) = _FIXED.unpack_from(buf, 0)
    if magic != MAGIC:
        raise NoPayloadFound()
    (crc,) = struct.unpack_from(">I", buf, 16)
    if crc != zlib.crc32(buf[:16]):
        raise HeaderCorrupt()
    if version != CONTAINER_VERSION:
        raise UnsupportedVersion(version=version)
    if flags & RESERVED_FLAG_MASK:
        raise UnsupportedVersion("Reserved header flags are set")
    try:
        kdf = KdfId(kdf_id)
        aead = AeadId(aead_id)
        ecc = EccId(ecc_id)
    except ValueError as exc:
        raise UnsupportedVersion("Unknown algorithm identifier in header") from exc
    fl = Flag(flags)
    if bool(fl & Flag.ENCRYPTED) != (aead != AeadId.NONE) or (aead != AeadId.NONE) != (
        kdf != KdfId.NONE
    ):
        raise HeaderCorrupt("Inconsistent encryption fields in header")
    if bool(fl & Flag.ECC) != (ecc != EccId.NONE):
        raise HeaderCorrupt("Inconsistent ECC fields in header")
    header = Header(flags=fl, algo_code=algo_code, body_len=body_len, kdf_id=kdf,
                    aead_id=aead, ecc_id=ecc, ecc_param=ecc_param, version=version)
    return header, preamble_length(kdf != KdfId.NONE)


def parse_preamble(buf: bytes, limits: DecoderLimits) -> tuple[Header, int]:
    """Parse header + crypto block + body CRC. Returns (header, body_crc32)."""
    header, plen = parse_fixed_header(buf)
    if len(buf) < plen:
        raise PayloadCorrupt("Truncated payload header")
    off = FIXED_HEADER_LEN
    if header.kdf_id != KdfId.NONE:
        m_kib, t, p, salt, nonce = _CRYPTO.unpack_from(buf, off)
        if not (limits.kdf_m_kib_min <= m_kib <= limits.kdf_m_kib_max
                and 1 <= t <= limits.kdf_t_max and 1 <= p <= limits.kdf_p_max):
            raise ResourceLimitExceeded("Key-derivation parameters are outside the allowed bounds",
                                        m_kib=m_kib, t=t, p=p)
        header = Header(flags=header.flags, algo_code=header.algo_code, body_len=header.body_len,
                        kdf_id=header.kdf_id, aead_id=header.aead_id, ecc_id=header.ecc_id,
                        ecc_param=header.ecc_param, kdf=KdfParams(m_kib, t, p), salt=salt,
                        nonce=nonce, version=header.version)
        off += CRYPTO_BLOCK_LEN
    (body_crc,) = struct.unpack_from(">I", buf, off)
    return header, body_crc


def check_body(body: bytes, expected_crc: int) -> None:
    if zlib.crc32(body) != expected_crc:
        raise PayloadCorrupt()


# --------------------------------------------------------------------------- inner payload


class TlvType(IntEnum):
    FILENAME = 0x01
    DECLARED_MIME = 0x02
    ORIGINAL_SIZE = 0x03
    SHA256 = 0x04
    CREATED_AT = 0x05


@dataclass
class InnerPayload:
    content_type: int
    compression: Compression
    data: bytes  # stored (possibly compressed) bytes
    original_size: int
    sha256: bytes
    filename: str | None = None
    declared_mime: str | None = None
    created_at: int | None = None
    unknown_tlvs: dict[int, bytes] = field(default_factory=dict)

    def encode(self) -> bytes:
        meta = bytearray()

        def tlv(t: int, value: bytes) -> None:
            if len(value) > 0xFFFF:
                raise InvalidParameter("Metadata value too long")
            meta.extend(struct.pack(">BH", t, len(value)))
            meta.extend(value)

        if self.filename is not None:
            raw = self.filename.encode("utf-8")
            if len(raw) > 255:
                raise InvalidParameter("Filename too long")
            tlv(TlvType.FILENAME, raw)
        if self.declared_mime is not None:
            raw = self.declared_mime.encode("ascii", "replace")[:127]
            tlv(TlvType.DECLARED_MIME, raw)
        tlv(TlvType.ORIGINAL_SIZE, struct.pack(">Q", self.original_size))
        if len(self.sha256) != 32:
            raise InvalidParameter("SHA-256 must be 32 bytes")
        tlv(TlvType.SHA256, self.sha256)
        if self.created_at is not None:
            tlv(TlvType.CREATED_AT, struct.pack(">Q", self.created_at))
        return (
            struct.pack(">BBBH", INNER_VERSION, self.content_type, int(self.compression), len(meta))
            + bytes(meta)
            + struct.pack(">I", len(self.data))
            + self.data
        )

    @classmethod
    def decode(cls, buf: bytes, limits: DecoderLimits) -> InnerPayload:
        if len(buf) < INNER_FIXED_LEN:
            raise PayloadCorrupt("Payload too short")
        version, content_type, compression, meta_len = struct.unpack_from(">BBBH", buf, 0)
        if version != INNER_VERSION:
            raise UnsupportedVersion("Unsupported inner payload version", version=version)
        if content_type not in (1, 2):
            raise PayloadCorrupt("Unknown content type")
        try:
            comp = Compression(compression)
        except ValueError as exc:
            raise UnsupportedVersion("Unknown compression method") from exc
        if meta_len > limits.max_meta_len:
            raise ResourceLimitExceeded("Payload metadata too large")
        off = 5
        if off + meta_len + 4 > len(buf):
            raise PayloadCorrupt("Truncated payload metadata")
        meta_end = off + meta_len
        seen: set[int] = set()
        values: dict[int, bytes] = {}
        while off < meta_end:
            if off + 3 > meta_end:
                raise PayloadCorrupt("Malformed metadata record")
            t, ln = struct.unpack_from(">BH", buf, off)
            off += 3
            if off + ln > meta_end:
                raise PayloadCorrupt("Malformed metadata record")
            if t in seen:
                raise PayloadCorrupt("Duplicate metadata record")
            seen.add(t)
            values[t] = bytes(buf[off:off + ln])
            off += ln
        (data_len,) = struct.unpack_from(">I", buf, meta_end)
        data_start = meta_end + 4
        if data_start + data_len != len(buf):
            raise PayloadCorrupt("Payload length mismatch")
        if TlvType.ORIGINAL_SIZE not in values or len(values[TlvType.ORIGINAL_SIZE]) != 8:
            raise PayloadCorrupt("Missing original size")
        if TlvType.SHA256 not in values or len(values[TlvType.SHA256]) != 32:
            raise PayloadCorrupt("Missing payload hash")
        (original_size,) = struct.unpack(">Q", values[TlvType.ORIGINAL_SIZE])
        if original_size > limits.max_payload_bytes:
            raise ResourceLimitExceeded("Declared payload size exceeds the limit")
        if comp == Compression.NONE and original_size != data_len:
            raise PayloadCorrupt("Payload length mismatch")
        filename = None
        if TlvType.FILENAME in values:
            filename = values[TlvType.FILENAME].decode("utf-8", "replace")
        mime = None
        if TlvType.DECLARED_MIME in values:
            mime = values[TlvType.DECLARED_MIME].decode("ascii", "replace")
        created = None
        if TlvType.CREATED_AT in values and len(values[TlvType.CREATED_AT]) == 8:
            (created,) = struct.unpack(">Q", values[TlvType.CREATED_AT])
        known = {int(t) for t in TlvType}
        return cls(
            content_type=content_type, compression=comp, data=bytes(buf[data_start:]),
            original_size=original_size, sha256=values[TlvType.SHA256], filename=filename,
            declared_mime=mime, created_at=created,
            unknown_tlvs={t: v for t, v in values.items() if t not in known},
        )


# --------------------------------------------------------------------------- container v2
# Robust preamble (spec 04 §8): a fixed-size core, RS-encoded with a fixed code and
# written three times. The decoder majority-votes each bit across the copies, then
# RS-decodes, without needing to read any field first.

CONTAINER_V2 = 2
V2_ROBUST_NSYM = 24
V2_COPIES = 3
_V2_CORE = struct.Struct(">4sBBBBBBIIIBB16s12sI")
V2_CORE_LEN = _V2_CORE.size  # 56
V2_PREAMBLE_LEN = (V2_CORE_LEN + V2_ROBUST_NSYM) * V2_COPIES  # 240
V2_NSYM_CHOICES = (16, 32, 64)


@dataclass(frozen=True)
class RobustHeader:
    flags: Flag
    algo_code: int
    nsym: int
    body_len: int  # as embedded (after ECC)
    message_len: int  # before ECC
    body_crc: int  # CRC-32 of the body before ECC
    kdf: KdfParams | None = None
    salt: bytes | None = None
    nonce: bytes | None = None

    @property
    def encrypted(self) -> bool:
        return bool(self.flags & Flag.ENCRYPTED)

    def core(self) -> bytes:
        k = self.kdf or KdfParams(0, 0, 0)
        return _V2_CORE.pack(MAGIC, CONTAINER_V2, int(self.flags), self.algo_code,
                             int(EccId.REED_SOLOMON), self.nsym, 0, self.body_len,
                             self.message_len, k.m_kib, k.t, k.p, self.salt or bytes(16),
                             self.nonce or bytes(12), self.body_crc)

    def aad(self) -> bytes:
        """Associated data for AEAD: the core without the body CRC (computed after sealing)."""
        return self.core()[:-4]


def encode_robust_preamble(h: RobustHeader) -> bytes:
    from ..codec.ecc import _codec

    cw = bytes(_codec(V2_ROBUST_NSYM).encode(h.core()))
    return cw * V2_COPIES


def _majority(buf: bytes) -> tuple[bytes, int]:
    """Bitwise majority vote over the copies. Returns (voted codeword, bytes repaired)."""
    import numpy as np

    n = V2_CORE_LEN + V2_ROBUST_NSYM
    a = np.frombuffer(buf[:n * V2_COPIES], dtype=np.uint8).reshape(V2_COPIES, n)
    bits = np.unpackbits(a, axis=1)
    vote = (bits.sum(axis=0) * 2 > V2_COPIES).astype(np.uint8)
    voted = np.packbits(vote)
    repaired = int(np.count_nonzero((a != voted).any(axis=0)))
    return bytes(voted), repaired


def decode_robust_preamble(buf: bytes, limits: DecoderLimits) -> tuple[RobustHeader, int]:
    """Majority-vote, RS-decode and validate. Returns (header, bytes repaired by vote or RS).

    Reliable up to roughly 5 % random bit errors in the preamble region.
    """
    from reedsolo import ReedSolomonError

    from ..codec.ecc import _codec, encoded_length

    if len(buf) < V2_PREAMBLE_LEN:
        raise NoPayloadFound("Carrier too small to contain a payload")
    voted, repaired = _majority(buf)
    try:
        core, _, errata = _codec(V2_ROBUST_NSYM).decode(voted)
    except ReedSolomonError:
        raise NoPayloadFound() from None
    (magic, version, flags, algo_code, ecc_id, nsym, reserved, body_len, message_len,
     m_kib, t, p, salt, nonce, body_crc) = _V2_CORE.unpack(bytes(core))
    if magic != MAGIC:
        raise NoPayloadFound()
    if version != CONTAINER_V2:
        raise UnsupportedVersion(version=version)
    if flags & RESERVED_FLAG_MASK or reserved or ecc_id != EccId.REED_SOLOMON:
        raise UnsupportedVersion("Unknown fields in robust header")
    if nsym not in V2_NSYM_CHOICES or body_len != encoded_length(message_len, nsym):
        raise HeaderCorrupt("Inconsistent error-correction fields")
    fl = Flag(flags)
    if fl & Flag.KEYED_POSITIONS:
        raise HeaderCorrupt("Keyed positions are not supported with error correction")
    if message_len > limits.max_payload_bytes + 4096:
        raise HeaderCorrupt("Declared payload length exceeds the limit")
    kdf = None
    if fl & Flag.ENCRYPTED:
        if not (limits.kdf_m_kib_min <= m_kib <= limits.kdf_m_kib_max
                and 1 <= t <= limits.kdf_t_max and 1 <= p <= limits.kdf_p_max):
            raise ResourceLimitExceeded("Key-derivation parameters are outside the allowed bounds",
                                        m_kib=m_kib, t=t, p=p)
        kdf = KdfParams(m_kib, t, p)
    elif m_kib or t or p or any(salt) or any(nonce):
        raise HeaderCorrupt("Crypto fields set on an unencrypted payload")
    h = RobustHeader(fl, algo_code, nsym, body_len, message_len, body_crc, kdf,
                     salt if kdf else None, nonce if kdf else None)
    return h, repaired + len(errata)
