from fractions import Fraction

import numpy as np
import pytest

from umbra.core.errors import ResourceLimitExceeded, UnsupportedMedia
from umbra.metrics.video import compare_video
from umbra.video.io import (
    LoadedVideo,
    _bin,
    _rate,
    _run,
    ffmpeg_available,
    sniff_video,
)


def test_sniff_video_containers():
    assert sniff_video(b"\x1aE\xdf\xa3anything") == "matroska"
    assert sniff_video(b"xxxxftypisomxxxx") == "mp4"
    assert sniff_video(b"RIFFxxxxAVI ") == "avi"
    assert sniff_video(b"not-video") is None


def test_loaded_video_properties_and_validation():
    frames = np.zeros((3, 2, 4, 3), dtype=np.uint8)
    video = LoadedVideo(frames, "12/1", "ffv1", "matroska")

    assert video.n_frames == 3
    assert video.height == 2
    assert video.width == 4
    assert video.duration_s == 0.25
    assert video.channel_names == ["R", "G", "B"]
    assert video.dimensions()["frames"] == 3

    carrier = video.with_carrier(frames.copy())
    assert np.array_equal(carrier.frames, frames)
    assert carrier.source_codec == "ffv1"

    with pytest.raises(ValueError, match="frame shape/dtype mismatch"):
        video.with_carrier(np.zeros((1, 2, 4, 3), dtype=np.uint8))


def test_loaded_video_quality_metrics():
    cover = np.zeros((2, 2, 2, 3), dtype=np.uint8)
    stego = cover.copy()
    identical = compare_video(cover, stego)
    assert identical.mse == 0.0
    assert identical.psnr_db is None
    assert identical.changed_values == 0

    stego[0, 0, 0, 0] = 1
    changed = compare_video(cover, stego)
    assert changed.mse > 0
    assert changed.psnr_db is not None
    assert changed.changed_values == 1
    assert changed.frames_changed == 1
    assert changed.max_abs_change == 1

    with pytest.raises(ValueError, match="shape mismatch"):
        compare_video(cover, np.zeros((1, 2, 2, 3), dtype=np.uint8))


def test_video_helper_functions(monkeypatch):
    assert _rate("12/1") == Fraction(12, 1)
    assert _rate("0/0") == Fraction(0)
    assert _rate("bad") == Fraction(0)
    assert _rate("-12/1") == Fraction(0)

    monkeypatch.setattr("umbra.video.io.shutil.which", lambda name: f"/usr/bin/{name}" if name in {"ffmpeg", "ffprobe"} else None)
    assert ffmpeg_available()
    assert _bin("ffmpeg") == "/usr/bin/ffmpeg"

    monkeypatch.setattr("umbra.video.io.shutil.which", lambda name: None)
    assert not ffmpeg_available()
    with pytest.raises(UnsupportedMedia):
        _bin("ffmpeg")


def test_run_timeout(monkeypatch):
    import subprocess

    monkeypatch.setattr("umbra.video.io.shutil.which", lambda name: "/usr/bin/ffmpeg")

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd="ffmpeg", timeout=1)

    monkeypatch.setattr("umbra.video.io.subprocess.run", timeout)
    with pytest.raises(ResourceLimitExceeded):
        _run(["ffmpeg", "-v", "error"])


def test_run_success_and_process_error(monkeypatch):
    monkeypatch.setattr("umbra.video.io.shutil.which", lambda name: "/usr/bin/ffmpeg")

    class Result:
        returncode = 0
        stdout = b"ok"

    monkeypatch.setattr("umbra.video.io.subprocess.run", lambda *args, **kwargs: Result())
    assert _run(["ffmpeg", "-v", "error"]) == b"ok"

    class Failure:
        returncode = 1
        stdout = b""

    monkeypatch.setattr("umbra.video.io.subprocess.run", lambda *args, **kwargs: Failure())
    with pytest.raises(UnsupportedMedia):
        _run(["ffmpeg", "bad"])


def test_probe_invalid_json(monkeypatch, tmp_path):
    from umbra.video.io import _probe

    monkeypatch.setattr("umbra.video.io._run", lambda *args, **kwargs: b"not-json")
    with pytest.raises(UnsupportedMedia, match="could not be probed"):
        _probe(tmp_path / "input", "matroska")


def test_load_video_with_mocked_ffmpeg(monkeypatch):
    import json

    from umbra.video.io import load_video

    frames = np.zeros((2, 2, 2, 3), dtype=np.uint8)
    probe = {
        "streams": [
            {
                "codec_type": "video", "codec_name": "ffv1", "width": 2, "height": 2,
                "avg_frame_rate": "12/1", "r_frame_rate": "12/1", "nb_frames": "2",
                "pix_fmt": "gbrp",
            },
            {"codec_type": "audio", "codec_name": "aac"},
        ]
    }

    def fake_run(args, **kwargs):
        if args[0] == "ffprobe":
            return json.dumps(probe).encode()
        return frames.tobytes()

    monkeypatch.setattr("umbra.video.io._run", fake_run)

    video = load_video(b"\x1aE\xdf\xa3" + b"x" * 32)
    assert video.n_frames == 2
    assert video.source_codec == "ffv1"
    assert video.audio_codecs == ["aac"]
    assert video.audio_source is not None
    assert video.duration_s == 2 / 12


def test_save_video_writes_ffv1_output(monkeypatch):
    from umbra.video.io import save_video

    frames = np.zeros((1, 2, 2, 3), dtype=np.uint8)
    video = LoadedVideo(frames, "12/1", "ffv1", "matroska", "gbrp")

    def fake_run(args, stdin=None, **kwargs):
        Path(args[-1]).write_bytes(b"ffv1-mkv")
        return b""

    from pathlib import Path

    monkeypatch.setattr("umbra.video.io._run", fake_run)
    assert save_video(video) == b"ffv1-mkv"


def test_load_video_rejects_missing_stream_and_bad_codec(monkeypatch):
    import json

    from umbra.video.io import load_video

    monkeypatch.setattr(
        "umbra.video.io._run",
        lambda *args, **kwargs: json.dumps({"streams": []}).encode(),
    )
    with pytest.raises(UnsupportedMedia, match="no video stream"):
        load_video(b"\x1aE\xdf\xa3" + b"x" * 32)

    bad = {"streams": [{"codec_type": "video", "codec_name": "bad", "width": 2,
                        "height": 2, "avg_frame_rate": "12/1"}]}
    monkeypatch.setattr("umbra.video.io._run", lambda *args, **kwargs: json.dumps(bad).encode())
    with pytest.raises(UnsupportedMedia, match="Unsupported video codec"):
        load_video(b"\x1aE\xdf\xa3" + b"x" * 32)
