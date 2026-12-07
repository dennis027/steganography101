import hashlib
import struct
import zlib

import pytest

from umbra.core import container as c
from umbra.core.errors import (
    HeaderCorrupt,
    NoPayloadFound,
    PayloadCorrupt,
    ResourceLimitExceeded,
    UnsupportedVersion,
)

LIMITS = c.DecoderLimits()


def _inner(data=b"hello", **kw):
    return c.InnerPayload(content_type=1, compression=c.Compression.NONE, data=data,
                          original_size=len(data), sha256=hashlib.sha256(data).digest(), **kw)


def _frame(body=b"xyz", flags=None, **kw):
    h = c.Header(flags=flags if flags is not None else c.Flag(0), algo_code=1, body_len=len(body), **kw)
    return c.build_frame(h, body)


@pytest.mark.req("FR-CORE-01")
def test_plain_frame_layout():
    f = _frame(b"abc")
    assert f[:4] == b"UMBR"
    assert f[4] == 1
    assert len(f) == c.preamble_length(False) + 3 == 27
    header, crc = c.parse_preamble(f, LIMITS)
    assert header.body_len == 3 and header.algo_code == 1
    assert crc == zlib.crc32(b"abc")


@pytest.mark.req("FR-CORE-02")
def test_bad_magic_is_no_payload():
    with pytest.raises(NoPayloadFound):
        c.parse_fixed_header(b"\x00" * 20)


@pytest.mark.req("FR-CORE-02")
def test_header_bitflip_detected():
    f = bytearray(_frame())
    f[13] ^= 0x01  # inside body_len
    with pytest.raises(HeaderCorrupt):
        c.parse_fixed_header(bytes(f))


def _patched(version=1, flags=0, kdf=0, aead=0, ecc=0):
    fixed = struct.pack(">4sBBHBBBBI", b"UMBR", version, flags, 1, kdf, aead, ecc, 0, 0)
    return fixed + struct.pack(">I", zlib.crc32(fixed))


@pytest.mark.req("FR-CORE-02")
def test_unknown_version():
    with pytest.raises(UnsupportedVersion):
        c.parse_fixed_header(_patched(version=9))


def test_reserved_flags_rejected():
    with pytest.raises(UnsupportedVersion):
        c.parse_fixed_header(_patched(flags=0x80))


def test_inconsistent_crypto_fields():
    with pytest.raises(HeaderCorrupt):
        c.parse_fixed_header(_patched(flags=int(c.Flag.ENCRYPTED)))


def test_unknown_kdf_id():
    with pytest.raises(UnsupportedVersion):
        c.parse_fixed_header(_patched(flags=2, kdf=7, aead=1))


def test_body_crc():
    c.check_body(b"abc", zlib.crc32(b"abc"))
    with pytest.raises(PayloadCorrupt):
        c.check_body(b"abd", zlib.crc32(b"abc"))


@pytest.mark.req("FR-CRY-05")
def test_kdf_bounds_enforced_before_use():
    h = c.Header(flags=c.Flag.ENCRYPTED, algo_code=1, body_len=0, kdf_id=c.KdfId.ARGON2ID,
                 aead_id=c.AeadId.AES_256_GCM, kdf=c.KdfParams(m_kib=4 * 1024 * 1024, t=3, p=4),
                 salt=b"s" * 16, nonce=b"n" * 12)
    frame = c.build_frame(h, b"")
    with pytest.raises(ResourceLimitExceeded):
        c.parse_preamble(frame, LIMITS)


def test_crypto_block_roundtrip():
    h = c.Header(flags=c.Flag.ENCRYPTED, algo_code=1, body_len=2, kdf_id=c.KdfId.ARGON2ID,
                 aead_id=c.AeadId.AES_256_GCM, kdf=c.KdfParams(), salt=b"s" * 16, nonce=b"n" * 12)
    frame = c.build_frame(h, b"zz")
    parsed, _ = c.parse_preamble(frame, LIMITS)
    assert parsed.salt == b"s" * 16 and parsed.nonce == b"n" * 12
    assert parsed.kdf == c.KdfParams()
    assert parsed.header_bytes() == h.header_bytes()


def test_truncated_preamble():
    h = c.Header(flags=c.Flag.ENCRYPTED, algo_code=1, body_len=0, kdf_id=c.KdfId.ARGON2ID,
                 aead_id=c.AeadId.AES_256_GCM, kdf=c.KdfParams(), salt=b"s" * 16, nonce=b"n" * 12)
    with pytest.raises(PayloadCorrupt):
        c.parse_preamble(h.header_bytes()[:30], LIMITS)


# --- inner payload


def test_inner_roundtrip_with_metadata():
    inner = _inner(b"data", filename="a.txt", declared_mime="text/plain", created_at=123)
    out = c.InnerPayload.decode(inner.encode(), LIMITS)
    assert (out.data, out.filename, out.declared_mime, out.created_at) == (
        b"data", "a.txt", "text/plain", 123)


def test_inner_truncated():
    raw = _inner().encode()
    for cut in (0, 3, 10, len(raw) - 1):
        with pytest.raises(PayloadCorrupt):
            c.InnerPayload.decode(raw[:cut], LIMITS)


def test_inner_duplicate_tlv():
    raw = bytearray(_inner().encode())
    meta_len = struct.unpack_from(">H", raw, 3)[0]
    first = raw[5:5 + 11]  # ORIGINAL_SIZE record
    raw[5 + meta_len:5 + meta_len] = first
    struct.pack_into(">H", raw, 3, meta_len + 11)
    with pytest.raises(PayloadCorrupt, match="Duplicate"):
        c.InnerPayload.decode(bytes(raw), LIMITS)


def test_inner_unknown_tlv_skipped():
    raw = bytearray(_inner().encode())
    meta_len = struct.unpack_from(">H", raw, 3)[0]
    rec = struct.pack(">BH", 0x77, 2) + b"zz"
    raw[5 + meta_len:5 + meta_len] = rec
    struct.pack_into(">H", raw, 3, meta_len + len(rec))
    out = c.InnerPayload.decode(bytes(raw), LIMITS)
    assert out.unknown_tlvs == {0x77: b"zz"}


def test_inner_declared_size_limit():
    data = b"x"
    inner = c.InnerPayload(1, c.Compression.ZLIB, data, original_size=10**12,
                           sha256=hashlib.sha256(data).digest())
    with pytest.raises(ResourceLimitExceeded):
        c.InnerPayload.decode(inner.encode(), LIMITS)


def test_inner_unknown_version():
    raw = bytearray(_inner().encode())
    raw[0] = 9
    with pytest.raises(UnsupportedVersion):
        c.InnerPayload.decode(bytes(raw), LIMITS)
