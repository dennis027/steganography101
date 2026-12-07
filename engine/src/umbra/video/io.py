"""Video covers: decode to RGB frames with ffmpeg, write lossless FFV1 in Matroska (Phase 9).

Frame-based LSB steganography only survives if every frame is stored losslessly, so the output is
always FFV1 (planar RGB, intra-only) in an MKV container, whatever the input was. A lossy input
(H.264, VP9…) is decoded once to RGB; that decoded image *is* the cover, and quality metrics compare
against it. Audio streams are copied unchanged when the container allows it.

ffmpeg parses untrusted input, so it is invoked defensively:

* the container is sniffed from magic bytes and the matching demuxer is **forced** (``-f``), so
  ffmpeg never auto-probes a playlist or image-sequence format;
* ``-protocol_whitelist file`` (no network, no concat, no subfile tricks);
* the input is written to a private temporary directory; nothing is read from user paths;
* dimensions, frame count and pixel-frames are checked from ``ffprobe`` *before* decoding, and the
  decoded byte count is checked again afterwards;
* every subprocess has a timeout; stderr is never echoed to clients.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt

from ..core.errors import ResourceLimitExceeded, UnsupportedMedia

Frames = npt.NDArray[np.uint8]  # (n, height, width, 3) RGB

DEFAULT_MAX_PIXEL_FRAMES = 40_000_000  # frames × width × height (≈120 MB of RGB)
DEFAULT_MAX_FRAMES = 3_000
MAX_SIDE = 4096
MAX_FPS = 240
TIMEOUT_S = 120

# Decoders we are prepared to feed untrusted data to (all widely fuzzed, in-tree ffmpeg codecs).
ALLOWED_CODECS = {
    "ffv1", "rawvideo", "huffyuv", "ffvhuff", "utvideo", "png", "qtrle",  # lossless
    "h264", "hevc", "mpeg4", "mpeg2video", "vp8", "vp9", "av1", "mjpeg", "theora", "prores",
}
LOSSLESS_CODECS = {"ffv1", "rawvideo", "huffyuv", "ffvhuff", "utvideo", "png", "qtrle"}

_DEMUXER = {"matroska": "matroska", "mp4": "mov", "avi": "avi"}


def sniff_video(data: bytes) -> str | None:
    """Container family from magic bytes: 'matroska' (MKV/WebM), 'mp4' (MP4/MOV) or 'avi'."""
    if data[:4] == b"\x1aE\xdf\xa3":
        return "matroska"
    if len(data) >= 12 and data[4:8] == b"ftyp":
        return "mp4"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"AVI ":
        return "avi"
    return None


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


def _bin(name: str) -> str:
    """Absolute path of an ffmpeg tool (never a bare name resolved at exec time)."""
    path = shutil.which(name)
    if path is None:
        raise UnsupportedMedia("Video support is not installed on this server (ffmpeg missing)")
    return path


def _run(args: list[str], *, stdin: bytes | None = None, timeout: int = TIMEOUT_S) -> bytes:
    """Run an ffmpeg tool. ``args[0]`` is the tool name; arguments never pass through a shell."""
    cmd = [_bin(args[0]), *args[1:]]
    try:
        res = subprocess.run(cmd, input=stdin, capture_output=True, timeout=timeout,  # noqa: S603
                             check=False)
    except subprocess.TimeoutExpired:
        raise ResourceLimitExceeded("Video processing took too long", timeout_s=timeout) from None
    if res.returncode != 0:
        raise UnsupportedMedia("The video could not be processed (corrupt or unsupported stream)")
    return res.stdout


@dataclass
class LoadedVideo:
    frames: Frames
    fps: str  # exact rational, e.g. "30000/1001"
    source_codec: str
    source_container: str
    source_pix_fmt: str = ""
    audio_codecs: list[str] = field(default_factory=list)
    # Original file bytes, kept only so audio can be stream-copied into the output.
    audio_source: bytes | None = None
    warnings: list[str] = field(default_factory=list)
    format: str = "MKV"
    media: str = "video"

    @property
    def n_frames(self) -> int:
        return int(self.frames.shape[0])

    @property
    def height(self) -> int:
        return int(self.frames.shape[1])

    @property
    def width(self) -> int:
        return int(self.frames.shape[2])

    @property
    def duration_s(self) -> float:
        f = Fraction(self.fps)
        return float(self.n_frames / f) if f else 0.0

    # -- media-neutral carrier interface (see umbra.pipeline) -------------------------------
    @property
    def carrier(self) -> Frames:
        return self.frames

    @property
    def channel_names(self) -> list[str]:
        return ["R", "G", "B"]

    def with_carrier(self, frames: Frames) -> LoadedVideo:
        if frames.shape != self.frames.shape or frames.dtype != self.frames.dtype:
            raise ValueError("frame shape/dtype mismatch")
        return LoadedVideo(frames, self.fps, "ffv1", "matroska", "gbrp", list(self.audio_codecs),
                           self.audio_source, list(self.warnings))

    def dimensions(self) -> dict[str, Any]:
        return {"width": self.width, "height": self.height, "frames": self.n_frames,
                "fps": self.fps, "duration_s": round(self.duration_s, 3),
                "source_codec": self.source_codec, "audio": self.audio_codecs}

    def quality(self, stego: Frames, with_ssim: bool = True) -> Any:
        from ..metrics.video import compare_video

        return compare_video(self.frames, stego)


def _probe(path: Path, demuxer: str) -> dict[str, Any]:
    out = _run(["ffprobe", "-v", "error", "-protocol_whitelist", "file", "-f", demuxer,
                "-count_packets", "-print_format", "json", "-show_streams", "-show_format",
                str(path)], timeout=60)
    try:
        info: dict[str, Any] = json.loads(out)
    except ValueError:
        raise UnsupportedMedia("The video could not be probed") from None
    return info


def _rate(s: str) -> Fraction:
    try:
        f = Fraction(s)
    except (ValueError, ZeroDivisionError):
        return Fraction(0)
    return f if f > 0 else Fraction(0)


def load_video(data: bytes, max_pixel_frames: int = DEFAULT_MAX_PIXEL_FRAMES,
               max_frames: int = DEFAULT_MAX_FRAMES) -> LoadedVideo:
    family = sniff_video(data)
    if family is None:
        raise UnsupportedMedia("Not a supported video container (MKV/WebM, MP4/MOV or AVI)")
    demuxer = _DEMUXER[family]
    with tempfile.TemporaryDirectory(prefix="umbra-video-") as tmp:
        src = Path(tmp) / "input"
        src.write_bytes(data)
        info = _probe(src, demuxer)
        streams = info.get("streams", [])
        video = [s for s in streams if s.get("codec_type") == "video"
                 and not (s.get("disposition") or {}).get("attached_pic")]
        audio = [s for s in streams if s.get("codec_type") == "audio"]
        if not video:
            raise UnsupportedMedia("The file has no video stream")
        v = video[0]
        codec = str(v.get("codec_name", ""))
        if codec not in ALLOWED_CODECS:
            raise UnsupportedMedia("Unsupported video codec", codec=codec[:32])
        w, h = int(v.get("width") or 0), int(v.get("height") or 0)
        if not (0 < w <= MAX_SIDE and 0 < h <= MAX_SIDE):
            raise UnsupportedMedia("Video dimensions are invalid or too large", width=w, height=h)
        fps = _rate(str(v.get("avg_frame_rate") or "")) or _rate(str(v.get("r_frame_rate") or ""))
        if not 0 < fps <= MAX_FPS:
            raise UnsupportedMedia("Video frame rate is invalid", fps=str(fps))
        declared = int(v.get("nb_read_packets") or v.get("nb_frames") or 0)
        if declared > max_frames or declared * w * h > max_pixel_frames:
            raise ResourceLimitExceeded("Video is too long or too large for this operation",
                                        frames=declared, width=w, height=h,
                                        limit_pixel_frames=max_pixel_frames)
        cap = min(max_frames, max_pixel_frames // (w * h))
        raw = _run(["ffmpeg", "-v", "error", "-nostdin", "-protocol_whitelist", "file",
                    "-f", demuxer, "-i", str(src), "-map", "0:v:0", "-fps_mode", "passthrough",
                    "-frames:v", str(cap + 1), "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"])
    frame_bytes = w * h * 3
    n = len(raw) // frame_bytes
    if n == 0:
        raise UnsupportedMedia("The video stream contains no decodable frames")
    if n > cap:
        raise ResourceLimitExceeded("Video is too long or too large for this operation",
                                    frames=n, limit_pixel_frames=max_pixel_frames)
    frames = np.frombuffer(raw[: n * frame_bytes], dtype=np.uint8).reshape(n, h, w, 3).copy()
    pix_fmt = str(v.get("pix_fmt", ""))
    warnings: list[str] = []
    if codec not in LOSSLESS_CODECS:
        warnings.append(f"The source uses lossy {codec}; its decoded frames are the cover. The "
                        "output is lossless FFV1, and the payload survives only while it is not "
                        "re-encoded.")
    if pix_fmt and not pix_fmt.startswith(("rgb", "bgr", "gbr")):
        warnings.append(f"Frames were converted from {pix_fmt} to RGB; the output stores RGB.")
    if declared and declared != n:
        warnings.append(f"The container declared {declared} frames; {n} were decoded.")
    if _rate(str(v.get("r_frame_rate") or "")) not in (Fraction(0), fps):
        warnings.append("Variable frame rate: the output uses the average rate.")
    if audio:
        warnings.append("Audio is copied unchanged; it carries no payload.")
    return LoadedVideo(frames, f"{fps.numerator}/{fps.denominator}", codec, family, pix_fmt,
                       [str(a.get("codec_name", "?")) for a in audio], data if audio else None,
                       warnings)


def save_video(video: LoadedVideo) -> bytes:
    """Encode frames as FFV1 (planar RGB, intra-only, per-slice CRCs) in Matroska."""
    _, h, w, _ = video.frames.shape
    base = ["ffmpeg", "-v", "error", "-nostdin", "-protocol_whitelist", "file,pipe",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-framerate", video.fps,
            "-i", "pipe:0"]
    enc = ["-c:v", "ffv1", "-level", "3", "-g", "1", "-slicecrc", "1", "-pix_fmt", "gbrp",
           "-map_metadata", "-1", "-fflags", "+bitexact", "-flags:v", "+bitexact"]
    with tempfile.TemporaryDirectory(prefix="umbra-video-") as tmp:
        out = Path(tmp) / "out.mkv"
        raw = np.ascontiguousarray(video.frames).tobytes()
        if video.audio_source is not None and video.audio_codecs:
            src = Path(tmp) / "audio-src"
            src.write_bytes(video.audio_source)
            demuxer = _DEMUXER[sniff_video(video.audio_source) or "matroska"]
            try:
                _run([*base, "-f", demuxer, "-i", str(src), "-map", "0:v:0", "-map", "1:a",
                      "-c:a", "copy", *enc, "-f", "matroska", str(out)], stdin=raw)
                return out.read_bytes()
            except UnsupportedMedia:
                video.warnings.append("The audio could not be copied into Matroska; the "
                                      "output has no audio.")
        _run([*base, "-map", "0:v:0", *enc, "-f", "matroska", str(out)], stdin=raw)
        return out.read_bytes()
