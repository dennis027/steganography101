"""Forensic toolkit API and text steganography."""

import io
import zipfile

import pytest

from apps.audit.models import AuditLogEntry
from apps.operations.models import Operation, OperationKind, OperationStatus
from tests.conftest import png_bytes, upload


def _zip() -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("note.txt", "hidden")
    return b.getvalue()


def _jpeg_with_gps() -> bytes:
    import numpy as np
    from PIL import Image

    img = Image.fromarray(np.full((32, 32, 3), 120, np.uint8))
    exif = Image.Exif()
    exif[0x010F] = "Cam"
    exif[0x8825] = {1: "N", 2: (10.0, 0.0, 0.0), 3: "E", 4: (20.0, 30.0, 0.0)}
    b = io.BytesIO()
    img.save(b, "JPEG", exif=exif)
    return b.getvalue()


@pytest.mark.django_db
def test_metadata_and_scrub(client_for):
    c = client_for("investigator")
    r = c.post("/api/v1/tools/metadata", {"file": upload(_jpeg_with_gps(), "p.jpg", "image/jpeg")},
               format="multipart")
    assert r.status_code == 200 and r.json()["location"] == {"latitude": 10.0, "longitude": 20.5}
    r = c.post("/api/v1/tools/scrub", {"file": upload(_jpeg_with_gps(), "p.jpg", "image/jpeg")},
               format="multipart")
    assert r.status_code == 200 and "attachment" in r["Content-Disposition"]
    assert "APP1" in r["X-Umbra-Removed"] and r["Content-Type"] == "image/jpeg"
    assert AuditLogEntry.objects.filter(action="tools.scrub").exists()


@pytest.mark.django_db
def test_ela_bitplane_diff(client_for):
    c = client_for("operator")
    png = png_bytes(seed=4)
    r = c.post("/api/v1/tools/ela", {"file": upload(png), "quality": "85"}, format="multipart")
    assert r.status_code == 200 and r.json()["image"].startswith("data:image/png;base64,")
    r = c.post("/api/v1/tools/bitplane", {"file": upload(png), "channel": "B", "bit": "7"},
               format="multipart")
    assert r.status_code == 200 and r.json()["channel"] == "B"
    r = c.post("/api/v1/tools/bitplane", {"file": upload(png), "channel": "Q", "bit": "0"},
               format="multipart")
    assert r.status_code == 400
    r = c.post("/api/v1/tools/diff", {"a": upload(png), "b": upload(png, "b.png")}, format="multipart")
    assert r.status_code == 200 and r.json()["identical"] is True


@pytest.mark.django_db
def test_hidden_scan_and_inert_carve(client_for):
    c = client_for("investigator")
    data = png_bytes(seed=5) + _zip()
    r = c.post("/api/v1/tools/hidden", {"file": upload(data)}, format="multipart")
    f = next(x for x in r.json()["findings"] if x["where"] == "trailing")
    assert "ZIP" in f["label"]
    r = c.post("/api/v1/tools/carve", {"file": upload(data), "offset": str(f["offset"]),
                                       "length": str(f["length"])}, format="multipart")
    assert r.status_code == 200 and r["Content-Type"] == "application/octet-stream"
    assert r["Content-Security-Policy"] == "default-src 'none'; sandbox"
    assert zipfile.ZipFile(io.BytesIO(r.content)).read("note.txt") == b"hidden"


@pytest.mark.django_db
@pytest.mark.parametrize("role", ["auditor", "admin", "norole"])
def test_tools_roles(client_for, role):
    r = client_for(role).post("/api/v1/tools/metadata", {"file": upload(png_bytes())},
                              format="multipart")
    assert r.status_code == 403


@pytest.mark.django_db
def test_text_stego_roundtrip_and_operations(client_for):
    op = client_for("operator")
    r = op.post("/api/v1/stego/text/embed", {"cover": "See you at lunch tomorrow.",
                                             "message": "drop at 4pm", "password": "pw-Text-12345"},
                format="json")
    assert r.status_code == 200, r.content
    stego = r.json()["stego_text"]
    assert stego != "See you at lunch tomorrow." and r.json()["encrypted"]
    inv = client_for("investigator")
    bad = inv.post("/api/v1/stego/text/extract", {"text": stego, "password": "nope-nope-1"},
                   format="json")
    assert bad.status_code == 422 and bad.json()["code"] == "AUTHENTICATION_FAILED"
    ok = inv.post("/api/v1/stego/text/extract", {"text": stego, "password": "pw-Text-12345"},
                  format="json")
    assert ok.status_code == 200 and ok.json()["message"] == "drop at 4pm"
    ops = Operation.objects
    assert ops.filter(kind=OperationKind.TEXT_EMBED, status=OperationStatus.SUCCEEDED).count() == 1
    assert ops.filter(kind=OperationKind.TEXT_EXTRACT, status=OperationStatus.FAILED).count() == 1
    assert "pw-Text-12345" not in str(list(AuditLogEntry.objects.values_list("details", flat=True)))
    assert client_for("investigator").post("/api/v1/stego/text/embed", {"cover": "a", "message": "b"},
                                           format="json").status_code == 403


# ---- File profile, JPEG analysis, spectrogram ------------------------------------------------

def _wav(seconds: float = 0.5, rate: int = 8000) -> bytes:
    import struct

    import numpy as np

    t = np.arange(int(rate * seconds)) / rate
    pcm = (np.sin(2 * np.pi * 440 * t) * 12000).astype("<i2").tobytes()
    return (b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVEfmt "
            + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16)
            + b"data" + struct.pack("<I", len(pcm)) + pcm)


@pytest.mark.django_db
def test_file_profile_flags_renamed_archive(client_for):
    c = client_for("investigator")
    r = c.post("/api/v1/tools/profile", {"file": upload(_zip(), "invoice.pdf", "application/pdf")},
               format="multipart")
    assert r.status_code == 200, r.content
    body = r.json()
    assert body["type"]["mime"] == "application/zip" and body["extension_mismatch"] is True
    assert len(body["sha256"]) == 64 and len(body["byte_histogram"]) == 256
    e = AuditLogEntry.objects.filter(action="tools.profile").order_by("seq").last()
    assert e.details["kind"] == "application/zip" and "password" not in str(e.details)


@pytest.mark.django_db
def test_jpeg_analysis(client_for):
    c = client_for("operator")
    r = c.post("/api/v1/tools/jpeg", {"file": upload(_jpeg_with_gps(), "p.jpg", "image/jpeg")},
               format="multipart")
    assert r.status_code == 200, r.content
    body = r.json()
    assert body["estimated_quality"] == 75 and body["quality_exact"] is True
    assert any(s["label"] == "EXIF metadata" for s in body["segments"])
    r = c.post("/api/v1/tools/jpeg", {"file": upload(png_bytes())}, format="multipart")
    assert r.status_code == 415


@pytest.mark.django_db
def test_spectrogram(client_for):
    c = client_for("investigator")
    r = c.post("/api/v1/tools/spectrogram",
               {"file": upload(_wav(), "a.wav", "audio/wav"), "fft_size": "512"},
               format="multipart")
    assert r.status_code == 200, r.content
    body = r.json()
    assert body["image"].startswith("data:image/png;base64,") and body["sample_rate"] == 8000
    assert body["height"] == 257 and body["duration_s"] == 0.5
    r = c.post("/api/v1/tools/spectrogram",
               {"file": upload(_wav(), "a.wav", "audio/wav"), "fft_size": "333"},
               format="multipart")
    assert r.status_code == 400
    assert client_for("auditor").post("/api/v1/tools/profile", {"file": upload(_zip())},
                                      format="multipart").status_code == 403
