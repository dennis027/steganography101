"""Phase 9: video steganography through the API (synchronous, FFV1 output)."""

import subprocess
import tempfile
from pathlib import Path

import numpy as np
import pytest

from apps.audit.models import AuditLogEntry
from apps.media_store.models import StoredFile
from apps.operations.models import Operation, OperationKind
from tests.api.test_audio_stego import wav_upload
from tests.conftest import upload


def video_bytes(n=10, h=48, w=64, codec=("-c:v", "ffv1"), ext="mkv") -> bytes:
    rng = np.random.default_rng(1)
    arr = rng.integers(0, 256, (n, h, w, 3), dtype=np.uint8)
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / f"v.{ext}"
        cmd = ["ffmpeg", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}",
               "-framerate", "10", "-i", "pipe:0", *codec, str(out)]
        subprocess.run(cmd, input=arr.tobytes(), check=True)  # noqa: S603
        return out.read_bytes()


def vupload(data, name="clip.mkv"):
    return upload(data, name, "video/x-matroska")


def _body(resp):
    return b"".join(resp.streaming_content) if resp.streaming else resp.content


@pytest.mark.django_db
def test_capacity_reports_frames(client_for):
    resp = client_for("operator").post("/api/v1/stego/video/capacity",
                                       {"cover": vupload(video_bytes())}, format="multipart")
    assert resp.status_code == 200, resp.content
    body = resp.json()
    assert body["image"]["media"] == "video" and body["image"]["frames"] == 10  # key predates audio/video
    assert body["capacity"]["algorithm"] == "video.ffv1.lsb.v1"
    assert body["capacity"]["theoretical_bits"] == 10 * 48 * 64 * 3


@pytest.mark.django_db
@pytest.mark.parametrize("algo", ["video.ffv1.lsb.v1", "video.ffv1.lsb.random.v1"])
def test_embed_download_extract(client_for, algo):
    c = client_for("operator")
    resp = c.post("/api/v1/stego/video/embed",
                  {"cover": vupload(video_bytes(), "holiday.mp4"), "text": "frames carry this",
                   "password": "pw", "algorithm": algo}, format="multipart")
    assert resp.status_code == 201, resp.content
    body = resp.json()
    assert body["stego_file"]["filename"].endswith(".mkv")
    assert body["quality"]["max_abs_change"] == 1
    f = StoredFile.objects.get(pk=body["stego_file"]["id"])
    assert f.detected_mime == "video/x-matroska" and f.media_kind == "VIDEO"
    stego = _body(c.get(f"/api/v1/files/{f.id}/download"))
    out = c.post("/api/v1/stego/video/extract", {"stego": vupload(stego), "password": "pw"},
                 format="multipart")
    assert out.status_code == 200, out.content
    assert out.json()["text"] == "frames carry this" and out.json()["algorithm"] == algo
    kinds = set(Operation.objects.values_list("kind", flat=True))
    assert {OperationKind.VIDEO_EMBED, OperationKind.VIDEO_EXTRACT} <= kinds
    entry = AuditLogEntry.objects.get(action="stego.embed")
    assert entry.details["media"] == "video" and "pw" not in str(entry.details)


@pytest.mark.django_db
def test_lossy_cover_is_converted_with_a_warning(client_for):
    data = video_bytes(codec=("-c:v", "libx264", "-pix_fmt", "yuv420p"), ext="mp4")
    resp = client_for("operator").post("/api/v1/stego/video/embed",
                                       {"cover": upload(data, "c.mp4", "video/mp4"), "text": "x"},
                                       format="multipart")
    assert resp.status_code == 201, resp.content
    assert any("lossy h264" in w for w in resp.json()["warnings"])


@pytest.mark.django_db
def test_wrong_media_and_limits(client_for, settings):
    c = client_for("operator")
    wav = c.post("/api/v1/stego/video/embed", {"cover": wav_upload(), "text": "x"},
                 format="multipart")
    assert wav.status_code == 415
    png = c.post("/api/v1/stego/video/embed",
                 {"cover": upload(b"\x89PNG\r\n\x1a\n" + b"\0" * 64), "text": "x"},
                 format="multipart")
    assert png.status_code == 415
    settings.UMBRA_MAX_SYNC_VIDEO_PIXEL_FRAMES = 48 * 64 * 5
    big = c.post("/api/v1/stego/video/embed", {"cover": vupload(video_bytes()), "text": "x"},
                 format="multipart")
    assert big.status_code == 413 and big.json()["code"] == "LIMIT_EXCEEDED"
