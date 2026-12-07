"""Phase 2 cryptography tests (FR-CRY-01..06)."""

import zlib

import numpy as np
import pytest

from umbra import pipeline
from umbra.codec.compression import decompress, maybe_compress
from umbra.core import container as c
from umbra.core.errors import (
    AuthenticationFailed,
    InvalidParameter,
    NoPayloadFound,
    NoPayloadOrWrongPassword,
    PasswordRequired,
    PayloadCorrupt,
    ResourceLimitExceeded,
)
from umbra.core.types import ContentType, Profile
from umbra.crypto import aead
from umbra.crypto.kdf import derive_master_key
from umbra.crypto.keys import derive_keys
from umbra.image.io import LoadedImage, load_image, save_png

SEQ = "image.lsb.sequential.v1"
FAST = c.KdfParams(m_kib=8192, t=1, p=1)  # test-speed parameters (still within bounds)


def cover(h=96, w=96, seed=0):
    px = np.random.default_rng(seed).integers(0, 256, (h, w, 3), dtype=np.uint8)
    return LoadedImage(px, None, "PNG", "RGB")


# ---------------------------------------------------------------- primitives


@pytest.mark.req("FR-CRY-02")
def test_argon2id_rfc9106_style_vector():
    """Argon2id output is deterministic for fixed inputs and matches argon2-cffi's reference."""
    from argon2.low_level import Type, hash_secret_raw

    salt = b"\x02" * 16
    expected = hash_secret_raw(b"password", salt, time_cost=3, memory_cost=8192, parallelism=4,
                               hash_len=32, type=Type.ID)
    got = derive_master_key("password", salt, c.KdfParams(8192, 3, 4))
    assert got == expected
    assert derive_master_key("password", b"\x03" * 16, c.KdfParams(8192, 3, 4)) != expected


def test_password_unicode_normalised():
    salt = b"\x01" * 16
    composed = "café"
    decomposed = "café"
    assert derive_master_key(composed, salt, FAST) == derive_master_key(decomposed, salt, FAST)


def test_empty_password_rejected():
    with pytest.raises(InvalidParameter):
        derive_master_key("", b"\x01" * 16, FAST)


def test_kdf_param_bounds():
    with pytest.raises(ResourceLimitExceeded):
        derive_master_key("pw", b"\x01" * 16, c.KdfParams(m_kib=10**7, t=1, p=1))


def test_aes_gcm_nist_known_answer():
    """NIST GCM test case 14 (AES-256, 96-bit IV, empty AAD, 16-byte zero plaintext)."""
    key = bytes(32)
    nonce = bytes(12)
    ct = aead.seal(key, nonce, bytes(16), b"")
    assert ct.hex() == "cea7403d4d606b6e074ec5d3baf39d18" + "d0d1c8a799996bf0265b98b5d48ab919"


def test_aead_tamper_detected():
    key, nonce = bytes(range(32)), bytes(12)
    ct = bytearray(aead.seal(key, nonce, b"attack at dawn", b"hdr"))
    assert aead.open_(key, nonce, bytes(ct), b"hdr") == b"attack at dawn"
    with pytest.raises(AuthenticationFailed):
        aead.open_(key, nonce, bytes(ct), b"hdX")
    ct[0] ^= 1
    with pytest.raises(AuthenticationFailed):
        aead.open_(key, nonce, bytes(ct), b"hdr")


def test_key_separation():
    keys = derive_keys(b"\x00" * 32)
    assert len({keys.enc, keys.perm}) == 2 and len(keys.len_mask) == 4
    assert "redacted" in repr(keys)


# ---------------------------------------------------------------- compression


@pytest.mark.req("FR-CRY-01")
def test_compress_only_when_smaller():
    data, method = maybe_compress(b"a" * 1000)
    assert method == c.Compression.ZLIB and len(data) < 1000
    rnd = np.random.default_rng(0).bytes(1000)
    data, method = maybe_compress(rnd)
    assert method == c.Compression.NONE and data == rnd


def test_decompress_bomb_and_mismatch():
    bomb = zlib.compress(b"\0" * 10_000_000)
    with pytest.raises(PayloadCorrupt):  # declares 100 bytes, inflates to 10 MB
        decompress(bomb, c.Compression.ZLIB, 100, 10**9)
    with pytest.raises(ResourceLimitExceeded):
        decompress(bomb, c.Compression.ZLIB, 10_000_000, 1_000_000)
    with pytest.raises(PayloadCorrupt):
        decompress(b"not zlib", c.Compression.ZLIB, 5, 100)


# ---------------------------------------------------------------- pipeline: marked + password


def _embed(text="classified: the eagle has landed", **kw):
    kw.setdefault("kdf_params", FAST)
    return pipeline.embed(cover(), pipeline.Payload.from_text(text), SEQ, **kw)


@pytest.mark.req("FR-CRY-03")
def test_encrypted_roundtrip():
    res = _embed(password="correct horse battery staple")
    assert res.encrypted
    back = load_image(save_png(res.stego))
    out = pipeline.extract(back, password="correct horse battery staple")
    assert out.text == "classified: the eagle has landed"
    assert out.encrypted and out.profile is Profile.MARKED


@pytest.mark.req("FR-CRY-04")
def test_wrong_password_reveals_nothing():
    res = _embed(password="right")
    with pytest.raises(AuthenticationFailed) as ei:
        pipeline.extract(res.stego, password="wrong")
    assert "eagle" not in repr(ei.value.to_dict())


def test_missing_password():
    res = _embed(password="pw")
    with pytest.raises(PasswordRequired):
        pipeline.extract(res.stego)


def test_plaintext_not_visible_in_carrier():
    res = _embed(text="SUPERSECRETMARKER" * 3, password="pw", compress=False)
    from umbra.core.bits import bits_to_bytes
    from umbra.image.algorithms import get_algorithm

    raw = bits_to_bytes(get_algorithm(SEQ).extract_bits(res.stego.pixels, res.frame_bytes * 8))
    assert b"SUPERSECRETMARKER" not in raw


@pytest.mark.req("FR-CRY-03")
def test_header_tamper_fails_authentication():
    """Flip the COMPRESSED flag and fix the header CRC: AAD binding must catch it."""
    from umbra.core.bits import bits_to_bytes, bytes_to_bits
    from umbra.image.algorithms import get_algorithm

    algo = get_algorithm(SEQ)
    res = _embed(password="pw", compress=False)
    frame = bytearray(bits_to_bytes(algo.extract_bits(res.stego.pixels, res.frame_bytes * 8)))
    frame[5] ^= int(c.Flag.COMPRESSED)
    frame[16:20] = zlib.crc32(bytes(frame[:16])).to_bytes(4, "big")
    px = algo.embed_bits(res.stego.pixels, bytes_to_bits(bytes(frame)))
    with pytest.raises(AuthenticationFailed):
        pipeline.extract(res.stego.with_pixels(px), password="pw")


def test_each_embedding_uses_fresh_salt_and_nonce():
    a = _embed(password="pw")
    b = _embed(password="pw")
    assert not np.array_equal(a.stego.pixels, b.stego.pixels)


def test_compression_flag_roundtrip():
    res = _embed(text="repeat " * 200, password="pw")
    assert res.compressed
    assert pipeline.extract(res.stego, password="pw").text == "repeat " * 200
    plain = pipeline.embed(cover(), pipeline.Payload.from_text("repeat " * 200), SEQ)
    assert plain.compressed
    assert pipeline.extract(plain.stego).text == "repeat " * 200


def test_corruption_distinguished_from_wrong_password():
    res = _embed(password="pw")
    px = res.stego.pixels.copy().reshape(-1)
    px[(c.preamble_length(True) + 3) * 8] ^= 1
    with pytest.raises(PayloadCorrupt):
        pipeline.extract(res.stego.with_pixels(px.reshape(res.stego.pixels.shape)), password="pw")


def test_encrypted_capacity_overhead():
    rep = pipeline.capacity_report(cover(), SEQ, encrypted=True)
    assert rep.overhead_bytes["crypto"] == c.CRYPTO_BLOCK_LEN + c.GCM_TAG_LEN


# ---------------------------------------------------------------- stealth profile


@pytest.mark.req("FR-CRY-06")
def test_stealth_roundtrip_and_no_marker():
    res = _embed(password="pw", profile=Profile.STEALTH)
    assert res.profile is Profile.STEALTH
    with pytest.raises(NoPayloadFound):
        pipeline.extract(res.stego)  # no magic visible
    out = pipeline.extract(res.stego, SEQ, password="pw", profile=Profile.STEALTH)
    assert out.text.startswith("classified")
    # auto profile: marked fails, falls back to stealth when a password is given
    assert pipeline.extract(res.stego, password="pw").profile is Profile.STEALTH


@pytest.mark.req("FR-CRY-06")
def test_stealth_wrong_password_and_clean_image_indistinguishable():
    res = _embed(password="pw", profile=Profile.STEALTH)
    with pytest.raises(NoPayloadOrWrongPassword):
        pipeline.extract(res.stego, SEQ, password="nope", profile=Profile.STEALTH)
    with pytest.raises(NoPayloadOrWrongPassword):
        pipeline.extract(cover(seed=5), SEQ, password="pw", profile=Profile.STEALTH)


def test_stealth_requires_password():
    with pytest.raises(InvalidParameter):
        pipeline.embed(cover(), pipeline.Payload.from_text("x"), SEQ, profile=Profile.STEALTH)


def test_stealth_frame_looks_random():
    """Monobit check on the embedded frame: proportion of ones close to 0.5."""
    from umbra.image.algorithms import get_algorithm

    payload = pipeline.Payload(ContentType.TEXT, b"A" * 2000)
    res = pipeline.embed(cover(128, 128), payload, SEQ, password="pw",
                         profile=Profile.STEALTH, kdf_params=FAST, compress=False)
    bits = get_algorithm(SEQ).extract_bits(res.stego.pixels, res.frame_bytes * 8)
    assert abs(bits.mean() - 0.5) < 0.02
