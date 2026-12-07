"""Phase 3: arbitrary file payloads (FR-IMG-07, FR-IMG-08)."""

import io
import zipfile

import numpy as np
import pytest

from tests.conftest import natural_like
from umbra import pipeline
from umbra.core import container as c
from umbra.core.errors import ResourceLimitExceeded, UnsupportedMedia
from umbra.core.types import ContentType
from umbra.forensics.filetype import identify
from umbra.forensics.hashing import digest_bytes, digest_stream
from umbra.image.bitplane import hide_image, reveal_image
from umbra.image.io import LoadedImage, load_image, save_png
from umbra.metrics.image import psnr

SEQ = "image.lsb.sequential.v1"
FAST = c.KdfParams(m_kib=8192, t=1, p=1)


def cover(h=256, w=256):
    return LoadedImage(natural_like(h, w, 3, seed=7), None, "PNG", "RGB")


def make_pdf() -> bytes:
    return (b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
            b"2 0 obj<</Type/Pages/Kids[]/Count 0>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n")


def make_zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("readme.txt", "evidence bundle " * 50)
        zf.writestr("data.csv", "a,b\n1,2\n")
    return buf.getvalue()


def make_docx_like() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("word/document.xml", "<doc/>")
    return buf.getvalue()


def small_png() -> bytes:
    from tests.conftest import encode

    return encode(natural_like(24, 24, 3, seed=9))


@pytest.mark.req("FR-IMG-07")
@pytest.mark.parametrize(
    ("name", "data", "mime"),
    [
        ("report.pdf", make_pdf(), "application/pdf"),
        ("bundle.zip", make_zip(), "application/zip"),
        ("photo.png", small_png(), "image/png"),
        ("notes.txt", "line one\nline two ✓\n".encode(), "text/plain"),
        ("memo.docx", make_docx_like(),
         "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    ],
)
@pytest.mark.parametrize("password", [None, "file-pass"])
def test_file_roundtrip(name, data, mime, password):
    payload = pipeline.Payload.from_file(data, name)
    assert pipeline.validate_payload(payload).mime == mime
    res = pipeline.embed(cover(), payload, SEQ, password=password, kdf_params=FAST)
    out = pipeline.extract(load_image(save_png(res.stego)), password=password)
    assert out.content_type is ContentType.FILE
    assert out.data == data
    assert out.filename == name
    assert out.sha256 == digest_bytes(data).sha256 == res.payload_sha256
    assert out.integrity_verified


def test_extension_is_not_trusted():
    payload = pipeline.Payload.from_file(make_pdf(), "holiday.jpg")
    assert pipeline.validate_payload(payload).mime == "application/pdf"


@pytest.mark.req("NFR-SEC-04")
@pytest.mark.parametrize("data", [b"MZ\x90\x00" + b"\0" * 60, b"\x7fELF\x02\x01" + b"\0" * 58,
                                  b"#!/bin/sh\nrm -rf ~\n"])
def test_executables_refused_by_default(data):
    with pytest.raises(UnsupportedMedia):
        pipeline.validate_payload(pipeline.Payload.from_file(data, "tool.bin"))


def test_size_limit():
    with pytest.raises(ResourceLimitExceeded):
        pipeline.validate_payload(pipeline.Payload.from_file(b"x" * 101, "a.txt"), max_bytes=100)


def test_traversal_filename_sanitised_on_embed_and_extract():
    payload = pipeline.Payload.from_file(b"data", "../../../etc/cron.d/evil")
    assert payload.filename == "evil"
    res = pipeline.embed(cover(), payload, SEQ)
    assert pipeline.extract(res.stego).filename == "evil"


def test_malicious_filename_in_container_sanitised_on_extract():
    """A crafted container carrying '../' in its filename TLV is sanitised when read."""
    raw = pipeline.Payload(ContentType.FILE, b"x", "../../outside.txt")  # bypasses from_file
    res = pipeline.embed(cover(), raw, SEQ)
    assert pipeline.extract(res.stego).filename == "outside.txt"


def test_capacity_check_for_files():
    big = pipeline.Payload.from_file(np.random.default_rng(0).bytes(30_000), "rand.bin")
    rep = pipeline.capacity_report(cover(128, 128), SEQ, big)
    assert rep.fits is False


# --------------------------------------------------------------- identification & hashing


@pytest.mark.parametrize(
    ("data", "category"),
    [(b"RIFF\0\0\0\0WAVEfmt ", "audio"), (b"\0\0\0\x18ftypmp42", "video"),
     (b"\x1f\x8b\x08", "archive"), (b"\x00\x01\x02\xff" * 10, "unknown"), (b"", "text")],
)
def test_identify(data, category):
    assert identify(data).category == category


def test_streaming_digest_matches():
    data = np.random.default_rng(1).bytes(3_000_000)
    assert digest_stream(io.BytesIO(data)) == digest_bytes(data)
    assert digest_stream([data[:10], data[10:]]) == digest_bytes(data)


# --------------------------------------------------------------- visual bit-plane mode


@pytest.mark.req("FR-IMG-08")
def test_bitplane_image_in_image():
    cov = cover(64, 64)
    secret = LoadedImage(natural_like(32, 32, 3, seed=11), None, "PNG", "RGB")
    stego = hide_image(cov, secret, bits=3)
    assert np.abs(stego.pixels.astype(int) - cov.pixels.astype(int)).max() <= 7
    revealed = reveal_image(stego, bits=3)
    from PIL import Image

    expected = np.asarray(Image.fromarray(secret.pixels).resize((64, 64),
                                                                Image.Resampling.LANCZOS))
    assert psnr(revealed, expected & 0xE0) == float("inf")


def test_bitplane_grayscale_cover_with_colour_secret():
    cov = LoadedImage(natural_like(16, 16, 1), None, "PNG", "L")
    secret = LoadedImage(natural_like(16, 16, 3), None, "PNG", "RGB")
    assert hide_image(cov, secret, 2).pixels.shape == (16, 16, 1)


def test_bitplane_bits_validated():
    with pytest.raises(Exception):  # noqa: B017
        hide_image(cover(8, 8), cover(8, 8), bits=6)
