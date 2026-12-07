"""Malicious upload corpus (threat model #12, #13, #15, #18; NFR-SEC-03)."""

import struct
import zlib

import pytest

from tests.conftest import png_bytes, upload


def _chunk(t: bytes, d: bytes) -> bytes:
    return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))


def png_bomb() -> bytes:
    ihdr = struct.pack(">IIBBBBB", 60_000, 60_000, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(b"\0" * 64))
            + _chunk(b"IEND", b""))


CORPUS = {
    "garbage": (b"\x00\x01garbage" * 50, "UNSUPPORTED_MEDIA", 415),
    "html_as_png": (b"<html><script>alert(1)</script></html>", "UNSUPPORTED_MEDIA", 415),
    "svg": (b'<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"/>', "UNSUPPORTED_MEDIA", 415),
    "truncated_png": (png_bytes(64, 64)[:300], "UNSUPPORTED_MEDIA", 415),
    "decompression_bomb": (png_bomb(), "LIMIT_EXCEEDED", 413),
    "jpeg_cover": (b"\xff\xd8\xff\xe0" + b"\0" * 100, "UNSUPPORTED_MEDIA", 415),
    "exe_named_png": (b"MZ\x90\x00" + b"\0" * 200, "UNSUPPORTED_MEDIA", 415),
}


@pytest.mark.django_db
@pytest.mark.req("NFR-SEC-03")
@pytest.mark.parametrize("name", list(CORPUS))
def test_malicious_covers_rejected(client_for, name):
    data, code, status = CORPUS[name]
    resp = client_for("operator").post("/api/v1/stego/image/embed",
                                       {"cover": upload(data, "innocent.png"), "text": "x"},
                                       format="multipart")
    assert resp.status_code == status, resp.content[:300]
    assert resp["Content-Type"] == "application/problem+json"
    assert resp.json()["code"] == code


@pytest.mark.django_db
def test_upload_size_limit(client_for, settings):
    settings.UMBRA_MAX_IMAGE_BYTES = 1000
    resp = client_for("operator").post("/api/v1/stego/image/capacity",
                                       {"cover": upload(png_bytes(64, 64))}, format="multipart")
    assert resp.status_code == 413
    assert resp.json()["code"] == "PAYLOAD_TOO_LARGE"


@pytest.mark.django_db
def test_executable_payload_refused(client_for):
    resp = client_for("operator").post(
        "/api/v1/stego/image/embed",
        {"cover": upload(png_bytes(96, 96)),
         "payload_file": upload(b"\x7fELF\x02\x01\x01" + b"\0" * 100, "tool.pdf", "application/pdf")},
        format="multipart")
    assert resp.status_code == 415


@pytest.mark.django_db
def test_both_text_and_file_rejected(client_for):
    resp = client_for("operator").post(
        "/api/v1/stego/image/embed",
        {"cover": upload(png_bytes()), "text": "a", "payload_file": upload(b"b", "b.txt")},
        format="multipart")
    assert resp.status_code == 400


@pytest.mark.django_db
def test_unknown_algorithm_rejected(client_for):
    resp = client_for("operator").post(
        "/api/v1/stego/image/embed",
        {"cover": upload(png_bytes()), "text": "a", "algorithm": "../../etc/passwd"},
        format="multipart")
    assert resp.status_code == 400


@pytest.mark.django_db
def test_storage_paths_never_derived_from_names(client_for, settings):
    from pathlib import Path

    client_for("operator").post(
        "/api/v1/stego/image/embed",
        {"cover": upload(png_bytes(), "../../../../evil.png"), "text": "a"}, format="multipart")
    names = [p.name for p in Path(settings.UMBRA_STORE_ROOT).rglob("*") if p.is_file()]
    assert names and all(len(n) == 64 for n in names)
