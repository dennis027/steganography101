"""Phase 8: Reed–Solomon ECC, container v2 (robust preamble) and the robustness matrix."""

import os
import random

import numpy as np
import pytest

from tests.conftest import encode, natural_like
from umbra import pipeline
from umbra.codec import ecc
from umbra.core import container as c
from umbra.core.errors import (
    CapacityExceeded,
    InvalidParameter,
    NoPayloadFound,
    PasswordRequired,
    PayloadCorrupt,
)
from umbra.core.types import Profile
from umbra.image.io import LoadedImage, load_image, save_png
from umbra.robustness import ATTACKS, robustness_matrix

FAST = c.KdfParams(m_kib=8192, t=1, p=1)


def cover(n=256):
    return load_image(encode(natural_like(n, n, 3, seed=3)))


# ----------------------------------------------------------------------------- codec
@pytest.mark.parametrize("nsym", [16, 32, 64])
@pytest.mark.parametrize("size", [1, 100, 191, 239, 1000])
def test_rs_corrects_up_to_half_nsym_per_codeword(nsym, size):
    msg = os.urandom(size)
    enc = bytearray(ecc.encode(msg, nsym))
    assert len(enc) == ecc.encoded_length(size, nsym)
    lengths = ecc.codeword_lengths(size, nsym)
    # Corrupt exactly nsym//2 bytes in every codeword (at de-interleaved positions).
    cws = ecc.deinterleave(bytes(enc), lengths)
    r = random.Random(size + nsym)
    for cw in cws:
        for i in r.sample(range(len(cw)), min(nsym // 2, len(cw))):
            cw[i] ^= 0xA5
    out = ecc.decode(ecc.interleave([bytes(x) for x in cws]), size, nsym)
    assert out.message == msg and out.corrected_bytes > 0


def test_interleaving_spreads_bursts():
    msg = os.urandom(2000)  # 9 codewords at nsym=32
    enc = bytearray(ecc.encode(msg, 32))
    for i in range(500, 500 + 9 * 16):  # a burst of 16 bytes per codeword, contiguous
        enc[i] ^= 0xFF
    assert ecc.decode(bytes(enc), 2000, 32).message == msg


def test_too_many_errors_raise_never_wrong_data():
    msg = os.urandom(300)
    enc = bytearray(ecc.encode(msg, 16))
    for i in range(0, len(enc), 2):
        enc[i] ^= 0x01
    with pytest.raises(PayloadCorrupt):
        ecc.decode(bytes(enc), 300, 16)


def test_levels():
    assert ecc.nsym_for("high") == 64 and ecc.nsym_for(None) == 0 and ecc.nsym_for(32) == 32
    with pytest.raises(InvalidParameter):
        ecc.nsym_for("ultra")
    with pytest.raises(InvalidParameter):
        ecc.nsym_for(10)


# ----------------------------------------------------------------------------- container v2
def _robust(**kw):
    base = {"flags": c.Flag.ECC, "algo_code": 7, "nsym": 32,
            "body_len": ecc.encoded_length(500, 32), "message_len": 500, "body_crc": 99}
    return c.RobustHeader(**{**base, **kw})


def test_robust_preamble_survives_heavy_bit_errors():
    pre = bytearray(c.encode_robust_preamble(_robust()))
    assert len(pre) == c.V2_PREAMBLE_LEN
    r = random.Random(0)
    for i in range(len(pre) * 8):
        if r.random() < 0.05:  # 5 % BER (vote → ~0.7 %, well inside RS(80, 56))
            pre[i // 8] ^= 1 << (i % 8)
    h, fixed = c.decode_robust_preamble(bytes(pre), c.DecoderLimits())
    assert h == _robust() and fixed > 0


@pytest.mark.parametrize("bad", [
    {"nsym": 20},  # not an allowed strength
    {"body_len": 1},  # inconsistent with message_len
    {"flags": c.Flag.ECC | c.Flag.KEYED_POSITIONS},
    {"message_len": 200_000_000, "body_len": ecc.encoded_length(200_000_000, 32)},
])
def test_robust_preamble_validation(bad):
    with pytest.raises((c.HeaderCorrupt, c.ResourceLimitExceeded, PayloadCorrupt)):
        c.decode_robust_preamble(c.encode_robust_preamble(_robust(**bad)), c.DecoderLimits())


def test_robust_preamble_rejects_crypto_fields_without_encryption():
    h = _robust(salt=b"x" * 16)
    with pytest.raises(c.HeaderCorrupt):
        c.decode_robust_preamble(c.encode_robust_preamble(h), c.DecoderLimits())


@pytest.mark.parametrize("algo_id", ["image.lsb.sequential.v1", "image.dct.qim.v1",
                                     "image.dwt.haar.qim.v1", "image.dct.luma.qim.v1"])
@pytest.mark.parametrize("level", ["low", "high"])
@pytest.mark.parametrize("password", [None, "pw-ecc"])
def test_v2_roundtrip_autodetect(algo_id, level, password):
    payload = pipeline.Payload.from_text("robust payload " * 6)
    cov = cover(512 if algo_id == "image.dct.luma.qim.v1" else 256)  # 3 bits per 64 px
    res = pipeline.embed(cov, payload, algo_id, ecc=level, password=password,
                         kdf_params=FAST, with_ssim=False)
    assert res.ecc_nsym == ecc.nsym_for(level) and res.capacity.ecc_nsym == res.ecc_nsym
    stego = load_image(save_png(res.stego))
    out = pipeline.extract(stego, password=password)
    assert out.data == payload.data and out.container_version == 2
    assert out.algorithm == algo_id and out.encrypted == bool(password)
    if password:
        with pytest.raises(PasswordRequired):
            pipeline.extract(stego)


def test_v2_corrects_flipped_carrier_bits():
    payload = pipeline.Payload.from_file(os.urandom(400), "x.bin")
    res = pipeline.embed(cover(), payload, "image.lsb.sequential.v1", ecc="high",
                         compress=False, with_ssim=False)
    px = res.stego.pixels.copy()
    flat = px.reshape(-1)
    idx = np.random.default_rng(0).choice(res.frame_bytes * 8, size=res.frame_bytes * 8 // 100,
                                          replace=False)  # 1 % bit errors inside the frame
    flat[idx] ^= 1
    out = pipeline.extract(LoadedImage(px, None, "PNG", "RGB"))
    assert out.data == payload.data and out.ecc_corrections > 0
    # The same damage without ECC is fatal (header or body, whichever the flips hit).
    with pytest.raises((PayloadCorrupt, NoPayloadFound, c.HeaderCorrupt)):
        plain = pipeline.embed(cover(), payload, "image.lsb.sequential.v1", compress=False,
                               with_ssim=False).stego.pixels.copy()
        plain.reshape(-1)[idx] ^= 1
        pipeline.extract(LoadedImage(plain, None, "PNG", "RGB"))


def test_v2_wrong_password_authentication_failed():
    from umbra.core.errors import AuthenticationFailed

    res = pipeline.embed(cover(), pipeline.Payload.from_text("x"), "image.dct.qim.v1",
                         ecc="low", password="right-pw", kdf_params=FAST, with_ssim=False)
    with pytest.raises(AuthenticationFailed):
        pipeline.extract(res.stego, password="wrong-pw")


@pytest.mark.parametrize(("kwargs", "msg"), [
    ({"algorithm_id": "image.lsb.random.v1", "password": "p"}, "keyed"),
    ({"algorithm_id": "image.lsb.sequential.v1", "password": "p",
      "profile": Profile.STEALTH}, "marked"),
])
def test_ecc_refused_where_unsupported(kwargs, msg):
    with pytest.raises(InvalidParameter, match=msg):
        pipeline.embed(cover(), pipeline.Payload.from_text("x"), ecc="low", kdf_params=FAST,
                       **kwargs)


@pytest.mark.parametrize("level", ["low", "medium", "high"])
def test_ecc_capacity_report_can_be_filled(level):
    cov = cover()
    rep = pipeline.capacity_report(cov, "image.dwt.haar.qim.v1", ecc=level)
    n = rep.usable_bytes - pipeline.Payload.from_file(b"", None).metadata_overhead()
    data = os.urandom(n)
    res = pipeline.embed(cov, pipeline.Payload.from_file(data, None), "image.dwt.haar.qim.v1",
                         ecc=level, compress=False, with_ssim=False)
    assert pipeline.extract(res.stego).data == data
    with pytest.raises(CapacityExceeded):
        pipeline.embed(cov, pipeline.Payload.from_file(os.urandom(n + 64), None),
                       "image.dwt.haar.qim.v1", ecc=level, compress=False, with_ssim=False)


def test_v1_frames_still_decode():
    res = pipeline.embed(cover(96), pipeline.Payload.from_text("legacy"), with_ssim=False)
    out = pipeline.extract(res.stego)
    assert out.text == "legacy" and out.container_version == 1


# ----------------------------------------------------------------------------- matrix
def test_robustness_matrix_is_measured_not_claimed():
    rep = robustness_matrix(cover(256), payload_bytes=48,
                            algorithms=["image.lsb.sequential.v1", "image.dct.luma.qim.v1",
                                        "image.lsb.random.v1"],
                            ecc_levels=("none", "high"),
                            attacks=["none", "jpeg75", "impulse", "crop"])
    rows = {(r.algorithm, r.ecc): r for r in rep.rows}
    assert rows[("image.lsb.random.v1", "high")].status == "not_applicable"
    for r in rep.rows:
        if r.status == "ok":
            cells = {x.attack: x for x in r.cells}
            assert cells["none"].recovered and cells["none"].ber == 0.0
            assert not cells["crop"].recovered and cells["crop"].ber is None
    lsb = {x.attack: x for x in rows[("image.lsb.sequential.v1", "none")].cells}
    assert not lsb["jpeg75"].recovered and lsb["jpeg75"].ber > 0.3  # LSB is fragile
    luma = {x.attack: x for x in rows[("image.dct.luma.qim.v1", "none")].cells}
    assert luma["jpeg75"].recovered  # the robust variant survives moderate JPEG
    ecc_lsb = {x.attack: x for x in rows[("image.lsb.sequential.v1", "high")].cells}
    assert ecc_lsb["impulse"].recovered and ecc_lsb["impulse"].ecc_corrections > 0
    assert set(rep.attacks) == {"none", "jpeg75", "impulse", "crop"}


def test_unknown_attack_rejected():
    with pytest.raises(InvalidParameter):
        robustness_matrix(cover(64), attacks=["gamma-ray"])


def test_attacks_preserve_dtype_and_channels():
    px = cover(64).pixels
    for name, (_, fn) in ATTACKS.items():
        out = fn(px, np.random.default_rng(0))
        assert out.dtype == np.uint8 and out.shape[2] == px.shape[2], name


def test_zero_usable_capacity_is_json_safe():
    import json

    tiny = load_image(encode(natural_like(16, 16, 3, seed=1)))
    rep = pipeline.capacity_report(tiny, "image.dct.luma.qim.v1",
                                   pipeline.Payload.from_text("x"))
    assert rep.usable_bytes == 0 and rep.fits is False and rep.utilisation_pct is None
    json.dumps(rep.to_dict(), allow_nan=False)


def test_adaptive_positions_lost_is_a_cell_not_a_crash():
    rep = robustness_matrix(cover(128), payload_bytes=64,
                            algorithms=["image.lsb.adaptive.v1"], ecc_levels=("none",),
                            attacks=["noise2", "jpeg75"])
    assert rep.rows[0].status == "ok" and len(rep.rows[0].cells) == 2
    assert all(not c.recovered for c in rep.rows[0].cells)
