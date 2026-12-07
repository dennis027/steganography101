"""Phase 5: audio steganography through the API."""

import io
import wave

import numpy as np
import pytest

from apps.audit.models import AuditLogEntry
from apps.media_store.models import MediaKind, StoredFile
from apps.operations.models import Operation, OperationKind
from tests.conftest import png_bytes, upload


def wav_bytes(frames=8000, channels=2, rate=8000, seed=0) -> bytes:
    rng = np.random.default_rng(seed)
    t = np.arange(frames)[:, None] / rate
    x = 0.3 * np.sin(2 * np.pi * 330 * t) + 0.01 * rng.normal(size=(frames, channels))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(np.clip(x * 32767, -32768, 32767).astype("<i2").tobytes())
    return buf.getvalue()


def wav_upload(data=None, name="cover.wav"):
    return upload(data or wav_bytes(), name, "audio/wav")


def _content(resp) -> bytes:
    return b"".join(resp.streaming_content) if resp.streaming else resp.content


@pytest.mark.django_db
def test_algorithms_lists_audio_as_available(client_for):
    algos = {a["id"]: a for a in client_for("operator").get("/api/v1/algorithms").json()["algorithms"]}
    assert algos["audio.wav.lsb.v1"]["status"] == "available"
    assert algos["audio.wav.lsb.v1"]["media"] == "audio"
    assert algos["audio.wav.lsb.random.v1"]["requires_password"] is True


@pytest.mark.django_db
def test_audio_capacity(client_for):
    resp = client_for("operator").post("/api/v1/stego/audio/capacity",
                                       {"cover": wav_upload(), "payload_bytes": 100},
                                       format="multipart")
    assert resp.status_code == 200, resp.json()
    body = resp.json()
    assert body["capacity"]["carrier_bytes"] == 8000 * 2 // 8
    assert body["capacity"]["media"] == "audio" and body["capacity"]["sample_rate"] == 8000
    assert body["image"]["duration_s"] == 1.0 and body["image"]["channels"] == ["L", "R"]


@pytest.mark.django_db
@pytest.mark.parametrize("algo", ["audio.wav.lsb.v1", "audio.wav.lsb.random.v1"])
def test_audio_embed_download_extract(client_for, algo):
    c = client_for("operator")
    resp = c.post("/api/v1/stego/audio/embed",
                  {"cover": wav_upload(), "text": "the tape is in the cellar", "password": "pw",
                   "algorithm": algo}, format="multipart")
    assert resp.status_code == 201, resp.json()
    body = resp.json()
    assert body["quality"]["max_abs_change"] <= 1 and body["quality"]["snr_db"] > 60
    assert body["stego_file"]["filename"].endswith(".stego.wav")
    dl = c.get(f"/api/v1/files/{body['stego_file']['id']}/download")
    assert dl.status_code == 200 and dl["Content-Type"] == "audio/wav"
    stego = _content(dl)
    assert stego[:4] == b"RIFF"
    op = Operation.objects.get(id=body["operation_id"])
    assert op.kind == OperationKind.AUDIO_EMBED
    assert StoredFile.objects.get(id=body["stego_file"]["id"]).media_kind == MediaKind.AUDIO

    out = client_for("investigator").post("/api/v1/stego/audio/extract",
                                          {"stego": wav_upload(stego, "s.wav"), "password": "pw"},
                                          format="multipart")
    assert out.status_code == 200, out.json()
    assert out.json()["text"] == "the tape is in the cellar" and out.json()["algorithm"] == algo
    assert Operation.objects.get(id=out.json()["operation_id"]).kind == OperationKind.AUDIO_EXTRACT
    entry = AuditLogEntry.objects.filter(action="stego.embed").latest("seq")
    assert entry.details["media"] == "audio"


@pytest.mark.django_db
def test_audio_defaults_and_wrong_password(client_for):
    c = client_for("operator")
    resp = c.post("/api/v1/stego/audio/embed", {"cover": wav_upload(), "text": "x", "password": "a"},
                  format="multipart")
    assert resp.status_code == 201 and resp.json()["algorithm"] == "audio.wav.lsb.v1"
    stego = _content(c.get(f"/api/v1/files/{resp.json()['stego_file']['id']}/download"))
    bad = c.post("/api/v1/stego/audio/extract", {"stego": wav_upload(stego), "password": "b"},
                 format="multipart")
    assert bad.status_code == 422 and bad.json()["code"] == "AUTHENTICATION_FAILED"


@pytest.mark.django_db
def test_media_mismatches_rejected(client_for):
    c = client_for("operator")
    # image algorithm on the audio endpoint, and vice versa
    r1 = c.post("/api/v1/stego/audio/embed",
                {"cover": wav_upload(), "text": "x", "algorithm": "image.lsb.sequential.v1"},
                format="multipart")
    assert r1.status_code == 400 and "algorithm" in r1.json()["errors"]
    r2 = c.post("/api/v1/stego/image/embed",
                {"cover": upload(png_bytes()), "text": "x", "algorithm": "audio.wav.lsb.v1"},
                format="multipart")
    assert r2.status_code == 400
    # PNG sent to the audio endpoint, WAV sent to the image endpoint
    r3 = c.post("/api/v1/stego/audio/embed", {"cover": upload(png_bytes(), "x.wav"), "text": "x"},
                format="multipart")
    assert r3.status_code == 415 and r3.json()["code"] == "UNSUPPORTED_MEDIA"
    r4 = c.post("/api/v1/stego/image/embed", {"cover": wav_upload(), "text": "x"},
                format="multipart")
    assert r4.status_code == 415


@pytest.mark.django_db
def test_audio_limits(client_for, settings):
    settings.UMBRA_MAX_SYNC_AUDIO_FRAMES = 1000
    r = client_for("operator").post("/api/v1/stego/audio/embed",
                                    {"cover": wav_upload(), "text": "x"}, format="multipart")
    assert r.status_code == 413 and r.json()["code"] == "LIMIT_EXCEEDED"
    settings.UMBRA_MAX_SYNC_AUDIO_BYTES = 100
    r = client_for("operator").post("/api/v1/stego/audio/capacity", {"cover": wav_upload()},
                                    format="multipart")
    assert r.status_code == 413


@pytest.mark.django_db
def test_float_wav_rejected(client_for):
    data = bytearray(wav_bytes(frames=100))
    data[20:22] = (3).to_bytes(2, "little")  # format tag 3 = IEEE float
    r = client_for("operator").post("/api/v1/stego/audio/embed",
                                    {"cover": wav_upload(bytes(data)), "text": "x"},
                                    format="multipart")
    assert r.status_code == 415
