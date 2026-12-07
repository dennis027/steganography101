# ruff: noqa: S603, S607  (tests drive the local ffmpeg with fixed arguments)
"""Phase 9: video covers (ffmpeg decode → RGB frames → LSB → lossless FFV1).

Needs ffmpeg/ffprobe; skipped where they are absent. Run inside the backend image:
docker compose run --rm --no-deps -v "$PWD/engine:/engine" -w /engine api \
    python -m pytest -q -p no:cacheprovider -p no:django tests/unit/test_video.py
"""

from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import pytest

from umbra import pipeline
from umbra.core.container import KdfParams
from umbra.core.errors import NoPayloadFound, ResourceLimitExceeded, UnsupportedMedia
from umbra.core.registry import list_algorithms
from umbra.media import load_media, save_media
from umbra.video.io import ffmpeg_available, load_video, save_video, sniff_video

pytestmark = pytest.mark.skipif(not ffmpeg_available(), reason="ffmpeg not installed")

FAST = KdfParams(m_kib=8192, t=1, p=1)
MESSAGE = "Meet at the north gate. " * 20


def frames(n=12, h=48, w=64, seed=0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:h, 0:w]
    out = np.empty((n, h, w, 3), np.uint8)
    for i in range(n):
        base = (x * 3 + y * 2 + i * 7) % 256
        out[i] = np.clip(np.stack([base, (base + 80) % 256, 255 - base], -1)
                         + rng.integers(-3, 4, (h, w, 3)), 0, 255)
    return out


def encode(arr: np.ndarray, args: list[str], fmt: str, audio: bool = False) -> bytes:
    _, h, w, _ = arr.shape
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / f"v.{fmt}"
        cmd = ["ffmpeg", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}",
               "-framerate", "12", "-i", "pipe:0"]
        if audio:
            cmd += ["-f", "lavfi", "-i", "sine=frequency=440:duration=1", "-c:a", "aac", "-shortest"]
        subprocess.run(cmd + args + [str(out)], input=arr.tobytes(), check=True)
        return out.read_bytes()


def streams(data: bytes) -> list[dict]:
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "x"
        p.write_bytes(data)
        out = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", str(p)],
                             capture_output=True, check=True).stdout
    return json.loads(out)["streams"]


def test_registry_codes():
    assert {a.id: a.code for a in list_algorithms("video")} == {
        "video.ffv1.lsb.v1": 64, "video.ffv1.lsb.random.v1": 65}


def test_sniff():
    assert sniff_video(b"\x1aE\xdf\xa3" + b"\0" * 8) == "matroska"
    assert sniff_video(b"\0\0\0\x18ftypisom") == "mp4"
    assert sniff_video(b"RIFF\0\0\0\0AVI LIST") == "avi"
    assert sniff_video(b"RIFF\0\0\0\0WAVEfmt ") is None
    assert sniff_video(b"\x89PNG\r\n\x1a\n") is None


def test_ffv1_roundtrip_is_bit_exact():
    arr = frames()
    v = load_video(encode(arr, ["-c:v", "ffv1"], "mkv"))
    assert v.source_codec == "ffv1" and v.n_frames == 12 and v.fps == "12/1"
    assert np.array_equal(v.frames, arr)
    again = load_video(save_video(v))
    assert np.array_equal(again.frames, arr) and not again.warnings
    assert streams(save_video(v))[0]["codec_name"] == "ffv1"


@pytest.mark.parametrize("algo", ["video.ffv1.lsb.v1", "video.ffv1.lsb.random.v1"])
def test_embed_extract(algo):
    cover = load_media(encode(frames(), ["-c:v", "ffv1"], "mkv"))
    res = pipeline.embed(cover, pipeline.Payload.from_text(MESSAGE), algo, password="pw",
                         kdf_params=FAST, with_ssim=False)
    assert res.quality.max_abs_change == 1 and res.quality.psnr_db > 50
    rep = pipeline.capacity_report(cover, algo, encrypted=True)
    assert rep.media == "video" and rep.frames == 12 and rep.theoretical_bits == 12 * 48 * 64 * 3
    stego = load_media(save_media(res.stego))
    out = pipeline.extract(stego, password="pw")
    assert out.text == MESSAGE and out.algorithm == algo and out.integrity_verified
    if algo.endswith("random.v1"):  # keyed: changes spread over most frames
        assert res.quality.frames_changed > res.quality.frames_total // 2


def test_lossy_source_with_audio_becomes_ffv1_and_keeps_audio():
    data = encode(frames(), ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "28"], "mp4", audio=True)
    cover = load_media(data)
    assert cover.source_codec == "h264" and cover.audio_codecs == ["aac"]
    assert any("lossy h264" in w for w in cover.warnings)
    assert any("yuv420p" in w for w in cover.warnings)
    res = pipeline.embed(cover, pipeline.Payload.from_text("x" * 200), "video.ffv1.lsb.v1",
                         with_ssim=False)
    out_bytes = save_media(res.stego)
    kinds = {s["codec_type"]: s["codec_name"] for s in streams(out_bytes)}
    assert kinds == {"video": "ffv1", "audio": "aac"}
    assert pipeline.extract(load_media(out_bytes)).text == "x" * 200


def test_lossy_reencode_destroys_payload():
    cover = load_media(encode(frames(), ["-c:v", "ffv1"], "mkv"))
    res = pipeline.embed(cover, pipeline.Payload.from_text(MESSAGE), "video.ffv1.lsb.v1",
                         with_ssim=False)
    stego = save_media(res.stego)
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = Path(tmp) / "s.mkv", Path(tmp) / "r.mp4"
        src.write_bytes(stego)
        subprocess.run(["ffmpeg", "-v", "error", "-i", str(src), "-c:v", "libx264", "-crf", "18",
                        str(dst)], check=True)
        lossy = dst.read_bytes()
    with pytest.raises(NoPayloadFound):
        pipeline.extract(load_media(lossy))


def test_limits_checked_before_decoding():
    data = encode(frames(n=20), ["-c:v", "ffv1"], "mkv")
    with pytest.raises(ResourceLimitExceeded):
        load_video(data, max_pixel_frames=48 * 64 * 10)
    with pytest.raises(ResourceLimitExceeded):
        load_video(data, max_frames=5)


@pytest.mark.parametrize("data", [
    b"\x1aE\xdf\xa3" + bytes(range(256)) * 8,              # Matroska magic, garbage body
    b"\0\0\0\x18ftypisom" + b"#EXTM3U\n#EXT-X-VERSION:3\nhttp://x/\n",  # playlist inside "mp4"
    b"RIFF\0\0\0\0AVI " + b"\xff" * 64,
])
def test_hostile_inputs_rejected(data):
    with pytest.raises(UnsupportedMedia):
        load_video(data)


def test_not_a_video_is_not_routed_to_ffmpeg():
    with pytest.raises(UnsupportedMedia):
        load_video(b"\x89PNG\r\n\x1a\n" + b"\0" * 32)
