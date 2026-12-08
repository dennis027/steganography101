"""File profile, JPEG quantization analysis and audio spectrogram."""

from __future__ import annotations

import io
import os
import struct
import zipfile

import numpy as np
import pytest
from PIL import Image

from umbra.core.errors import InvalidParameter, UnsupportedMedia
from umbra.forensics.jpeg import STD_LUMA, analyse_jpeg, estimate_quality, scaled_table
from umbra.forensics.profile import file_profile, strings
from umbra.forensics.spectrum import spectrogram


def _jpeg(quality: int, subsampling: int = 2, **kw: object) -> bytes:
    rng = np.random.default_rng(1)
    img = Image.fromarray(rng.integers(0, 256, (48, 64, 3), dtype=np.uint8))
    b = io.BytesIO()
    img.save(b, "JPEG", quality=quality, subsampling=subsampling, **kw)
    return b.getvalue()


def _wav(samples: np.ndarray, rate: int = 44100) -> bytes:
    pcm = np.clip(samples * 32767, -32768, 32767).astype("<i2").tobytes()
    hdr = b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVEfmt " + struct.pack(
        "<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16) + b"data" + struct.pack("<I", len(pcm))
    return hdr + pcm


# ---- file profile ---------------------------------------------------------------------------

def test_profile_detects_disguised_zip_and_strings() -> None:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("readme.txt", "contact admin@example.org password=hunter2 https://evil.test/x")
    p = file_profile(b.getvalue(), "holiday.jpg")
    assert p["type"]["mime"] == "application/zip"
    assert p["extension_mismatch"] is True and p["expected_for_extension"] == ["image/jpeg"]
    assert any("extension" in n for n in p["notes"])
    tags = {s["tag"] for s in p["strings"]["interesting"]}
    assert {"email", "url"} & tags or "keyword" in tags
    assert len(p["byte_histogram"]) == 256 and sum(p["byte_histogram"]) == p["size"]


def test_profile_entropy_regions() -> None:
    data = bytes(8192) + os.urandom(16384) + b"A" * 8192
    p = file_profile(data, "blob.bin")
    assert p["extension_mismatch"] is False
    hi = p["high_entropy_regions"][0]
    assert 8192 - p["block_size"] <= hi["offset"] <= 8192 + p["block_size"]
    assert hi["length"] >= 16384 - 2 * p["block_size"]
    assert p["low_entropy_regions"]
    assert len(p["block_entropy"]) <= 512 and 0 < p["entropy"] < 8


def test_profile_empty_and_text() -> None:
    assert file_profile(b"", "x.txt")["size"] == 0
    p = file_profile(b"hello world, just text\n" * 20, "notes.txt")
    assert p["type"]["category"] == "text" and not p["extension_mismatch"]
    assert p["printable_ratio"] > 0.9


def test_strings_utf16_and_cap() -> None:
    s = strings("SECRET_TOKEN_VALUE".encode("utf-16le") + b"\x00" * 4 + b"plain ascii here")
    encs = {x["encoding"] for x in s["strings"]}
    assert encs == {"ascii", "utf-16le"}
    many = strings(b"\x00".join(b"string%05d" % i for i in range(1000)))
    assert many["total"] >= 300 and len(many["strings"]) == 300 and many["truncated"]


# ---- JPEG -----------------------------------------------------------------------------------

@pytest.mark.parametrize("q", [20, 50, 75, 90, 95])
def test_quality_estimate_matches_encoder(q: int) -> None:
    r = analyse_jpeg(_jpeg(q))
    assert r["estimated_quality"] == q and r["quality_exact"] is True
    assert r["subsampling"] == "4:2:0" and r["frame"]["width"] == 64
    assert {t["kind"] for t in r["tables"]} == {"luminance", "chrominance"}


def test_subsampling_progressive_and_trailing() -> None:
    r = analyse_jpeg(_jpeg(80, subsampling=0, progressive=True) + b"APPENDED")
    assert r["subsampling"] == "4:4:4" and r["progressive"] is True
    assert r["trailing_bytes"] == 8 and any("follow" in n for n in r["notes"])


def test_custom_tables_are_approximate() -> None:
    custom = [max(1, v // 3 + 1) for v in STD_LUMA]
    r = analyse_jpeg(_jpeg(80, qtables=[custom, custom]))
    assert r["quality_exact"] is False and any("approximation" in n for n in r["notes"])


def test_estimate_quality_helper() -> None:
    assert estimate_quality(scaled_table(STD_LUMA, 63), STD_LUMA)[:2] == (63, True)
    assert scaled_table(STD_LUMA, 100) == [1] * 64


def test_jpeg_rejects_non_jpeg() -> None:
    with pytest.raises(UnsupportedMedia):
        analyse_jpeg(b"\x89PNG\r\n\x1a\nxxxx")


# ---- spectrogram ----------------------------------------------------------------------------

def test_spectrogram_finds_high_tone() -> None:
    rate = 44100
    t = np.arange(rate) / rate
    r = spectrogram(_wav(0.5 * np.sin(2 * np.pi * 18000 * t), rate), fft_size=512)
    assert r["image"].startswith(b"\x89PNG") and r["height"] == 257
    top = next(b for b in r["bands"] if b["from_hz"] == 16000)
    assert top["share"] > 0.9 and any("16 kHz" in n for n in r["notes"])
    assert r["duration_s"] == 1.0 and r["coverage"] > 0.9
    assert r["peak_dbfs"] is not None and r["peak_dbfs"] < 0


def test_spectrogram_limits() -> None:
    with pytest.raises(InvalidParameter):
        spectrogram(_wav(np.zeros(4000)), fft_size=300)
    with pytest.raises(InvalidParameter):
        spectrogram(_wav(np.zeros(100)), fft_size=1024)
    long = spectrogram(_wav(np.random.default_rng(0).normal(0, 0.1, 44100 * 30)), fft_size=256)
    assert long["width"] <= 1600
