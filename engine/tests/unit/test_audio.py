"""Phase 5: WAV parsing and audio steganography (FR-AUD-*)."""

import io
import struct
import wave

import numpy as np
import pytest

from umbra import pipeline
from umbra.audio.io import LoadedAudio, load_wav, save_wav
from umbra.core import container as c
from umbra.core.errors import (
    AuthenticationFailed,
    InvalidParameter,
    NoPayloadOrWrongPassword,
    ResourceLimitExceeded,
    UnsupportedMedia,
)
from umbra.core.registry import get_algorithm, list_algorithms
from umbra.core.types import Profile

FAST = c.KdfParams(m_kib=8192, t=1, p=1)
DTYPES = {8: np.uint8, 16: np.int16, 24: np.int32, 32: np.int32}


def tone(frames=8000, channels=2, bits=16, rate=8000, seed=0) -> LoadedAudio:
    rng = np.random.default_rng(seed)
    t = np.arange(frames)[:, None] / rate
    x = 0.4 * np.sin(2 * np.pi * 440 * t * (1 + 0.1 * np.arange(channels))) + 0.01 * rng.normal(
        size=(frames, channels))
    full = 2 ** (bits - 1) - 1
    if bits == 8:
        s = np.clip(np.rint(x * 127 + 128), 0, 255).astype(np.uint8)
    else:
        s = np.clip(np.rint(x * full), -full - 1, full).astype(DTYPES[bits])
    return LoadedAudio(s, rate, bits)


def stdlib_wav(samples: np.ndarray, rate=8000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(samples.shape[1])
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(samples.astype("<i2").tobytes())
    return buf.getvalue()


# ----------------------------------------------------------------------------- WAV I/O
@pytest.mark.parametrize("bits", [8, 16, 24, 32])
@pytest.mark.parametrize("channels", [1, 2, 6])
def test_wav_roundtrip_is_lossless(bits, channels):
    a = tone(frames=1001, channels=channels, bits=bits)
    b = load_wav(save_wav(a))
    assert b.samples.dtype == a.samples.dtype
    assert np.array_equal(a.samples, b.samples)
    assert (b.sample_rate, b.bits_per_sample, b.channels) == (8000, bits, channels)
    assert save_wav(b) == save_wav(a)


def test_24bit_sign_extension():
    s = np.array([[-8388608], [-1], [0], [1], [8388607]], dtype=np.int32)
    assert np.array_equal(load_wav(save_wav(LoadedAudio(s, 8000, 24))).samples, s)


def test_interoperates_with_stdlib_wave():
    a = tone(frames=500, channels=2)
    assert np.array_equal(load_wav(stdlib_wav(a.samples)).samples, a.samples)
    with wave.open(io.BytesIO(save_wav(a))) as w:
        assert (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (2, 2, 8000)
        assert np.array_equal(np.frombuffer(w.readframes(500), "<i2").reshape(-1, 2), a.samples)


def _riff(*chunks: bytes) -> bytes:
    body = b"WAVE" + b"".join(chunks)
    return b"RIFF" + struct.pack("<I", len(body)) + body


def _chunk(cid: bytes, data: bytes) -> bytes:
    return cid + struct.pack("<I", len(data)) + data + (b"\0" if len(data) & 1 else b"")


def _fmt(tag=1, ch=1, rate=8000, bits=16, align=None) -> bytes:
    align = align if align is not None else ch * bits // 8
    return _chunk(b"fmt ", struct.pack("<HHIIHH", tag, ch, rate, rate * align, align, bits))


@pytest.mark.parametrize("data,why", [
    (b"not a wav file at all", "not riff"),
    (b"RF64" + b"\0" * 40, "rf64"),
    (_riff(_fmt(tag=3, bits=32), _chunk(b"data", b"\0" * 8)), "float"),
    (_riff(_fmt(tag=0x55), _chunk(b"data", b"\0" * 8)), "mp3"),
    (_riff(_fmt(bits=12), _chunk(b"data", b"\0" * 8)), "12-bit"),
    (_riff(_fmt(ch=0), _chunk(b"data", b"\0" * 8)), "zero channels"),
    (_riff(_fmt(ch=9), _chunk(b"data", b"\0" * 36)), "nine channels"),
    (_riff(_fmt(rate=0), _chunk(b"data", b"\0" * 8)), "zero rate"),
    (_riff(_fmt(align=3), _chunk(b"data", b"\0" * 8)), "bad align"),
    (_riff(_chunk(b"data", b"\0" * 8), _fmt()), "data before fmt"),
    (_riff(_fmt()), "no data"),
    (_riff(_fmt()[:-4]), "short fmt"),
    (_riff(_fmt(), b"LIST" + struct.pack("<I", 10_000) + b"xx"), "chunk past end"),
])
def test_malformed_wav_rejected(data, why):
    with pytest.raises(UnsupportedMedia):
        load_wav(data)


def test_frame_limit_checked_before_decoding():
    a = tone(frames=5000, channels=1)
    with pytest.raises(ResourceLimitExceeded):
        load_wav(save_wav(a), max_frames=4999)


def test_extra_chunks_and_truncation_warn():
    pcm = np.arange(-50, 50, dtype="<i2").tobytes()
    data = _riff(_fmt(), _chunk(b"LIST", b"INFOISFT\x04\x00\x00\x00umb\x00"), _chunk(b"data", pcm))
    a = load_wav(data)
    assert any("LIST" in w for w in a.warnings) and a.frames == 100
    t = load_wav(data[:-11])  # truncated data chunk
    assert t.frames == 94 and any("truncated" in w for w in t.warnings)


# ----------------------------------------------------------------------------- algorithms
AUDIO = [a.id for a in list_algorithms("audio")]


def test_audio_registry():
    assert {a.id: a.code for a in list_algorithms("audio")} == {
        "audio.wav.lsb.v1": 32, "audio.wav.lsb.random.v1": 33}
    assert all(a.info.media == "audio" for a in list_algorithms("audio"))


@pytest.mark.parametrize("algo_id", AUDIO)
@pytest.mark.parametrize("bits", [8, 16, 24, 32])
def test_lsb_only_and_dtype_preserved(algo_id, bits):
    algo = get_algorithm(algo_id)
    a = tone(frames=2000, channels=2, bits=bits)
    payload = np.random.default_rng(bits).integers(0, 2, 3000, dtype=np.uint8)
    out = algo.embed_bits(a.samples, payload, b"k" * 32)
    assert out.dtype == a.samples.dtype and out.shape == a.samples.shape
    d = out.astype(np.int64) - a.samples.astype(np.int64)
    assert np.abs(d).max() <= 1
    assert np.array_equal(algo.extract_bits(out, 3000, b"k" * 32), payload)


def test_keyed_audio_spreads_changes():
    algo = get_algorithm("audio.wav.lsb.random.v1")
    a = tone(frames=20000, channels=1)
    bits = np.random.default_rng(1).integers(0, 2, 2000, dtype=np.uint8)
    changed = np.flatnonzero(algo.embed_bits(a.samples, bits, b"k" * 32) != a.samples)
    assert changed.max() > 18000  # sequential would stop near sample 2000


# ----------------------------------------------------------------------------- pipeline
def roundtrip(res) -> LoadedAudio:
    return load_wav(save_wav(res.stego))


@pytest.mark.parametrize("bits", [8, 16, 24])
def test_pipeline_plain_autodetect(bits):
    res = pipeline.embed(tone(bits=bits), pipeline.Payload.from_text("audio ✓ secret"),
                         "audio.wav.lsb.v1")
    assert res.quality.max_abs_change <= 1 and res.capacity.media == "audio"
    assert res.capacity.sample_rate == 8000 and res.capacity.duration_s == 1.0
    out = pipeline.extract(roundtrip(res))
    assert out.text == "audio ✓ secret" and out.algorithm == "audio.wav.lsb.v1"


@pytest.mark.parametrize("algo_id", AUDIO)
def test_pipeline_encrypted_and_stealth(algo_id):
    msg = "meet at the bridge"
    res = pipeline.embed(tone(), pipeline.Payload.from_text(msg), algo_id, password="pw",
                         kdf_params=FAST)
    stego = roundtrip(res)
    assert pipeline.extract(stego, password="pw").text == msg
    with pytest.raises(AuthenticationFailed):
        pipeline.extract(stego, password="nope")
    res = pipeline.embed(tone(), pipeline.Payload.from_text(msg), algo_id, password="pw",
                         profile=Profile.STEALTH)
    assert pipeline.extract(roundtrip(res), password="pw").text == msg
    with pytest.raises(NoPayloadOrWrongPassword):
        pipeline.extract(roundtrip(res), password="nope", profile=Profile.STEALTH)


def test_file_payload_in_audio():
    pdf = b"%PDF-1.4\n" + bytes(range(256)) * 20
    res = pipeline.embed(tone(), pipeline.Payload.from_file(pdf, "report.pdf"), "audio.wav.lsb.v1",
                         password="pw", kdf_params=FAST)
    out = pipeline.extract(roundtrip(res), password="pw")
    assert out.data == pdf and out.filename == "report.pdf"


def test_media_mismatch_rejected():
    from tests.conftest import natural_like
    from umbra.image.io import LoadedImage

    img = LoadedImage(natural_like(32, 32), None, "PNG", "RGB")
    with pytest.raises(InvalidParameter):
        pipeline.embed(img, pipeline.Payload.from_text("x"), "audio.wav.lsb.v1")
    with pytest.raises(InvalidParameter):
        pipeline.embed(tone(), pipeline.Payload.from_text("x"), "image.lsb.sequential.v1")
    with pytest.raises(InvalidParameter):
        pipeline.capacity_report(tone(), "image.dct.qim.v1")


def test_capacity_and_quality_numbers():
    a = tone(frames=44100, channels=2, rate=44100)
    rep = pipeline.capacity_report(a, "audio.wav.lsb.v1")
    assert rep.carrier_bytes == 44100 * 2 // 8 and rep.channels_used == ["L", "R"]
    res = pipeline.embed(a, pipeline.Payload.from_file(bytes(5000), "z.bin"), "audio.wav.lsb.v1",
                         compress=False)
    q = res.quality
    assert q.snr_db > 70 and q.psnr_db > 95  # ±1 LSB noise on a −8 dBFS tone
    assert q.changed_values <= res.frame_bytes * 8


def test_silent_cover_snr_reported_as_zero():
    a = LoadedAudio(np.zeros((4000, 1), np.int16), 8000, 16)
    res = pipeline.embed(a, pipeline.Payload.from_text("x" * 50), "audio.wav.lsb.v1")
    assert res.quality.snr_db == 0.0 and res.quality.psnr_db is not None


def test_cover_never_modified():
    a = tone()
    before = a.samples.copy()
    pipeline.embed(a, pipeline.Payload.from_text("x"), "audio.wav.lsb.v1")
    assert np.array_equal(a.samples, before)
