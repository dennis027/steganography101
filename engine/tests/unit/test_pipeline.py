import hashlib
import math

import numpy as np
import pytest

from tests.conftest import encode, natural_like
from umbra import pipeline
from umbra.core import container as c
from umbra.core.bits import bits_to_bytes, bytes_to_bits
from umbra.core.errors import (
    CapacityExceeded,
    HeaderCorrupt,
    IntegrityMismatch,
    NoPayloadFound,
    PayloadCorrupt,
)
from umbra.core.types import ContentType
from umbra.image.algorithms import get_algorithm
from umbra.image.io import load_image, save_png

SEQ = "image.lsb.sequential.v1"


def cover(h=64, w=64, ch=3, seed=0):
    return load_image(encode(natural_like(h, w, ch, seed)))


@pytest.mark.req("FR-IMG-02")
@pytest.mark.req("FR-IMG-04")
def test_text_roundtrip_through_png_bytes():
    cov = cover()
    res = pipeline.embed(cov, pipeline.Payload.from_text("Meet at dawn ☀ — Ω"), SEQ)
    stego = load_image(save_png(res.stego))
    out = pipeline.extract(stego, SEQ)
    assert out.content_type is ContentType.TEXT
    assert out.text == "Meet at dawn ☀ — Ω"
    assert out.integrity_verified


@pytest.mark.req("FR-IMG-03")
def test_original_cover_preserved():
    data = encode(natural_like(32, 32))
    digest = hashlib.sha256(data).hexdigest()
    cov = load_image(data)
    px_before = cov.pixels.copy()
    pipeline.embed(cov, pipeline.Payload.from_text("x" * 50), SEQ)
    assert hashlib.sha256(data).hexdigest() == digest
    assert np.array_equal(cov.pixels, px_before)


def test_autodetect_algorithm():
    cov = cover()
    res = pipeline.embed(cov, pipeline.Payload.from_text("auto"), SEQ)
    assert pipeline.extract(res.stego).algorithm == SEQ


@pytest.mark.req("FR-IMG-04")
def test_clean_image_has_no_payload():
    with pytest.raises(NoPayloadFound):
        pipeline.extract(cover())
    with pytest.raises(NoPayloadFound):
        pipeline.extract(cover(), SEQ)


@pytest.mark.req("FR-IMG-04")
def test_corrupted_body_detected():
    res = pipeline.embed(cover(), pipeline.Payload.from_text("secret message"), SEQ)
    px = res.stego.pixels.copy().reshape(-1)
    px[c.preamble_length(False) * 8 + 5] ^= 1  # flip a body bit
    with pytest.raises(PayloadCorrupt):
        pipeline.extract(res.stego.with_pixels(px.reshape(res.stego.pixels.shape)), SEQ)


def test_corrupted_header_detected():
    res = pipeline.embed(cover(), pipeline.Payload.from_text("secret"), SEQ)
    px = res.stego.pixels.copy().reshape(-1)
    px[100] ^= 1  # inside body_len field (bytes 12..15 → bits 96..127)
    with pytest.raises(HeaderCorrupt):
        pipeline.extract(res.stego.with_pixels(px.reshape(res.stego.pixels.shape)), SEQ)


def test_forged_length_beyond_capacity_rejected():
    algo = get_algorithm(SEQ)
    cov = cover(16, 16)
    h = c.Header(flags=c.Flag(0), algo_code=1, body_len=10**6)
    fixed = h.header_bytes()
    px = algo.embed_bits(cov.pixels, bytes_to_bits(fixed))
    with pytest.raises(HeaderCorrupt):
        pipeline.extract(cov.with_pixels(px), SEQ)


def test_integrity_mismatch_detected():
    algo = get_algorithm(SEQ)
    inner = c.InnerPayload(1, c.Compression.NONE, b"abc", 3, hashlib.sha256(b"abd").digest())
    body = inner.encode()
    frame = c.build_frame(c.Header(flags=c.Flag(0), algo_code=1, body_len=len(body)), body)
    cov = cover()
    stego = cov.with_pixels(algo.embed_bits(cov.pixels, bytes_to_bits(frame)))
    with pytest.raises(IntegrityMismatch):
        pipeline.extract(stego, SEQ)


@pytest.mark.req("FR-IMG-05")
def test_capacity_report_numbers():
    cov = cover(20, 40)
    payload = pipeline.Payload.from_text("a" * 100)
    rep = pipeline.capacity_report(cov, SEQ, payload)
    assert rep.width == 40 and rep.height == 20
    assert rep.channels_used == ["R", "G", "B"]
    assert rep.bits_per_channel == 1
    assert rep.theoretical_bits == 20 * 40 * 3
    assert rep.carrier_bytes == 20 * 40 * 3 // 8 == 300
    overhead = sum(rep.overhead_bytes.values())
    assert overhead == 24 + pipeline.INNER_BASE_OVERHEAD == 79
    assert rep.usable_bytes == 300 - 79
    assert rep.fits is True
    assert rep.utilisation_pct == round(100 * 100 / 221, 4)
    big = pipeline.capacity_report(cov, SEQ, pipeline.Payload.from_text("a" * 222))
    assert big.fits is False


def test_capacity_exact_fit_and_one_over():
    cov = cover(20, 20)
    rep = pipeline.capacity_report(cov, SEQ)
    fits = pipeline.Payload.from_text("a" * rep.usable_bytes)
    assert pipeline.capacity_report(cov, SEQ, fits).fits
    out = pipeline.extract(pipeline.embed(cov, fits, SEQ, compress=False).stego, SEQ)
    assert len(out.data) == rep.usable_bytes
    over = pipeline.Payload.from_text("a" * (rep.usable_bytes + 1))
    with pytest.raises(CapacityExceeded):
        pipeline.embed(cov, over, SEQ, compress=False)
    # compressible data fits beyond the raw limit when compression is on
    res = pipeline.embed(cov, over, SEQ)
    assert res.compressed and pipeline.extract(res.stego).data == over.data


def test_full_capacity_psnr_matches_theory():
    """Random payload at ~1 bpc changes ~50% of LSBs: MSE≈0.5, PSNR≈51.1 dB."""
    cov = cover(128, 128, seed=3)
    rep = pipeline.capacity_report(cov, SEQ)
    rng = np.random.default_rng(0)
    payload = pipeline.Payload(ContentType.FILE, rng.bytes(rep.usable_bytes - 20), "r.bin")
    res = pipeline.embed(cov, payload, SEQ)
    assert res.quality.psnr_db is not None
    assert abs(res.quality.psnr_db - 10 * math.log10(255**2 / 0.5)) < 0.3
    assert res.quality.max_abs_change == 1


def test_grayscale_roundtrip():
    cov = cover(30, 30, ch=1)
    res = pipeline.embed(cov, pipeline.Payload.from_text("gray"), SEQ)
    assert pipeline.extract(load_image(save_png(res.stego)), SEQ).text == "gray"


def test_rgba_roundtrip_alpha_untouched():
    arr = np.dstack([natural_like(20, 20), np.full((20, 20), 77, np.uint8)])
    cov = load_image(encode(arr))
    res = pipeline.embed(cov, pipeline.Payload.from_text("alpha safe"), SEQ)
    back = load_image(save_png(res.stego))
    assert (back.alpha == 77).all()
    assert pipeline.extract(back).text == "alpha safe"


def test_empty_text_roundtrip():
    res = pipeline.embed(cover(), pipeline.Payload.from_text(""), SEQ)
    assert pipeline.extract(res.stego).text == ""


def test_frame_bits_readback_equal():
    cov = cover()
    res = pipeline.embed(cov, pipeline.Payload.from_text("hi"), SEQ)
    algo = get_algorithm(SEQ)
    frame = bits_to_bytes(algo.extract_bits(res.stego.pixels, res.frame_bytes * 8))
    assert frame.startswith(b"UMBR")


def test_cover_smaller_than_overhead():
    tiny = cover(4, 4)
    rep = pipeline.capacity_report(tiny, SEQ, pipeline.Payload.from_text(""))
    assert rep.usable_bytes == 0 and rep.fits is False
    with pytest.raises(CapacityExceeded):
        pipeline.embed(tiny, pipeline.Payload.from_text(""), SEQ)
