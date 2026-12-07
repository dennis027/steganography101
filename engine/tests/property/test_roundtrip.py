"""Property-based round-trip tests (NFR-REL-01)."""

import numpy as np
from hypothesis import HealthCheck, assume, given, settings
from hypothesis import strategies as st

from umbra import pipeline
from umbra.core.types import ContentType
from umbra.image.io import LoadedImage, load_image, save_png

SEQ = "image.lsb.sequential.v1"


@st.composite
def covers(draw):
    h = draw(st.integers(12, 48))
    w = draw(st.integers(12, 48))
    ch = draw(st.sampled_from([1, 3]))
    seed = draw(st.integers(0, 2**32 - 1))
    px = np.random.default_rng(seed).integers(0, 256, (h, w, ch), dtype=np.uint8)
    return LoadedImage(px, None, "PNG", "RGB" if ch == 3 else "L")


@settings(max_examples=200, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(cov=covers(), data=st.data())
def test_roundtrip_any_payload_that_fits(cov, data):
    rep = pipeline.capacity_report(cov, SEQ)
    assume(rep.carrier_bytes >= sum(rep.overhead_bytes.values()))
    usable = rep.usable_bytes
    payload_bytes = data.draw(st.binary(min_size=0, max_size=max(0, usable)))
    payload = pipeline.Payload(ContentType.FILE, payload_bytes, None)
    res = pipeline.embed(cov, payload, SEQ, with_ssim=False)
    assert res.quality.max_abs_change <= 1
    back = load_image(save_png(res.stego))
    out = pipeline.extract(back, SEQ)
    assert out.data == payload_bytes


@settings(max_examples=100, deadline=None)
@given(text=st.text(max_size=200))
def test_text_roundtrip_unicode(text):
    px = np.random.default_rng(0).integers(0, 256, (64, 64, 3), dtype=np.uint8)
    cov = LoadedImage(px, None, "PNG", "RGB")
    out = pipeline.extract(pipeline.embed(cov, pipeline.Payload.from_text(text), SEQ,
                                          with_ssim=False).stego)
    assert out.text == text


@settings(max_examples=100, deadline=None)
@given(cov=covers())
def test_capacity_never_overpromises(cov):
    rep = pipeline.capacity_report(cov, SEQ)
    assume(rep.carrier_bytes >= sum(rep.overhead_bytes.values()))
    payload = pipeline.Payload(ContentType.FILE, b"\xaa" * rep.usable_bytes, None)
    pipeline.embed(cov, payload, SEQ, with_ssim=False)  # must not raise


@st.composite
def audio_covers(draw):
    from umbra.audio.io import LoadedAudio

    frames = draw(st.integers(300, 3000))
    ch = draw(st.integers(1, 3))
    bits = draw(st.sampled_from([8, 16, 24]))
    seed = draw(st.integers(0, 2**32 - 1))
    rng = np.random.default_rng(seed)
    if bits == 8:
        s = rng.integers(0, 256, (frames, ch), dtype=np.uint8)
    elif bits == 16:
        s = rng.integers(-32768, 32768, (frames, ch), dtype=np.int16)
    else:
        s = rng.integers(-(2**23), 2**23, (frames, ch)).astype(np.int32)
    return LoadedAudio(s, 8000, bits)


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(cov=audio_covers(), data=st.data())
def test_audio_roundtrip_any_payload_that_fits(cov, data):
    from umbra.audio.io import load_wav, save_wav

    rep = pipeline.capacity_report(cov, "audio.wav.lsb.v1")
    assume(rep.usable_bytes > 0)
    payload_bytes = data.draw(st.binary(min_size=0, max_size=rep.usable_bytes))
    payload = pipeline.Payload(ContentType.FILE, payload_bytes, None)
    res = pipeline.embed(cov, payload, "audio.wav.lsb.v1")
    assert res.quality.max_abs_change <= 1
    assert pipeline.extract(load_wav(save_wav(res.stego))).data == payload_bytes
