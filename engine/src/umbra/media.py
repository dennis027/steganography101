"""Load and save any supported cover by content sniffing (never by extension)."""

from __future__ import annotations

from typing import Any

from .audio.io import LoadedAudio, is_wav, load_wav, save_wav
from .image.io import LoadedImage, load_image, save_png
from .video.io import LoadedVideo, load_video, save_video, sniff_video

DEFAULT_ALGORITHMS = {"image": "image.lsb.sequential.v1", "audio": "audio.wav.lsb.v1",
                      "video": "video.ffv1.lsb.v1"}
OUTPUT_EXTENSION = {"image": ".png", "audio": ".wav", "video": ".mkv"}


def load_media(data: bytes, **limits: Any) -> LoadedImage | LoadedAudio | LoadedVideo:
    """Decode an image, WAV or video cover. ``limits`` may carry ``max_pixels`` / ``max_frames``
    / ``max_pixel_frames``."""
    if sniff_video(data):
        return load_video(data, **({"max_pixel_frames": limits["max_pixel_frames"]}
                                   if "max_pixel_frames" in limits else {}))
    if is_wav(data):
        return load_wav(data, **({"max_frames": limits["max_frames"]}
                                 if "max_frames" in limits else {}))
    return load_image(data, **({"max_pixels": limits["max_pixels"]}
                               if "max_pixels" in limits else {}))


def save_media(obj: LoadedImage | LoadedAudio | LoadedVideo) -> bytes:
    if isinstance(obj, LoadedVideo):
        return save_video(obj)
    return save_wav(obj) if isinstance(obj, LoadedAudio) else save_png(obj)


def default_algorithm(media: str) -> str:
    return DEFAULT_ALGORITHMS[media]
