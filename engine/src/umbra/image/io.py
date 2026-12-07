"""Safe image loading and saving.

Rules (FR-IMG-01, FR-IMG-06, threat model #12):
- The format is decided by content sniffing, never by file extension.
- Dimensions are checked *before* pixel data is decoded (decompression bombs).
- Only 8-bit-per-channel data is used as a carrier. Palette images are converted
  to RGB with a warning, or rejected when ``allow_palette_conversion`` is False.
- The alpha channel is carried through unchanged and never used as a carrier.
"""

from __future__ import annotations

import io
import warnings
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import numpy.typing as npt
from PIL import Image, ImageFile, UnidentifiedImageError

from ..core.errors import ResourceLimitExceeded, UnsupportedMedia

DEFAULT_MAX_PIXELS = 50_000_000
LOSSLESS_FORMATS = {"PNG", "BMP"}
ANALYSIS_FORMATS = LOSSLESS_FORMATS | {"JPEG", "WEBP", "TIFF", "GIF"}

# Pillow's own guard is set far above ours; ours is checked explicitly first.
Image.MAX_IMAGE_PIXELS = DEFAULT_MAX_PIXELS * 4


@dataclass
class LoadedImage:
    """A decoded image split into carrier channels and passthrough alpha."""

    pixels: npt.NDArray[np.uint8]  # H x W x C (C = 1 or 3), carrier channels
    alpha: npt.NDArray[np.uint8] | None
    format: str
    original_mode: str
    icc_profile: bytes | None = None
    warnings: list[str] = field(default_factory=list)

    @property
    def height(self) -> int:
        return int(self.pixels.shape[0])

    @property
    def width(self) -> int:
        return int(self.pixels.shape[1])

    @property
    def channels(self) -> int:
        return int(self.pixels.shape[2])

    @property
    def channel_names(self) -> list[str]:
        return ["L"] if self.channels == 1 else ["R", "G", "B"]

    # -- media-neutral carrier interface (see umbra.pipeline) -------------------------------
    media = "image"

    @property
    def carrier(self) -> npt.NDArray[np.uint8]:
        return self.pixels

    def with_carrier(self, pixels: npt.NDArray[Any]) -> LoadedImage:
        return self.with_pixels(pixels.astype(np.uint8, copy=False))

    def dimensions(self) -> dict[str, Any]:
        return {"width": self.width, "height": self.height}

    def quality(self, stego: npt.NDArray[Any], with_ssim: bool = True) -> Any:
        from ..metrics.image import compare_images

        return compare_images(self.pixels, stego, with_ssim=with_ssim)

    def with_pixels(self, pixels: npt.NDArray[np.uint8]) -> LoadedImage:
        if pixels.shape != self.pixels.shape:
            raise ValueError("pixel shape mismatch")
        return LoadedImage(pixels, self.alpha, self.format, self.original_mode,
                           self.icc_profile, list(self.warnings))


def sniff_image_format(data: bytes) -> str | None:
    """Identify common image formats by magic bytes."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "PNG"
    if data[:2] == b"BM":
        return "BMP"
    if data[:3] == b"\xff\xd8\xff":
        return "JPEG"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "WEBP"
    if data[:4] in (b"II*\x00", b"MM\x00*"):
        return "TIFF"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "GIF"
    return None


def load_image(
    data: bytes,
    *,
    max_pixels: int = DEFAULT_MAX_PIXELS,
    allowed_formats: set[str] | frozenset[str] = frozenset(LOSSLESS_FORMATS),
    allow_palette_conversion: bool = True,
) -> LoadedImage:
    """Decode image bytes under resource limits into a :class:`LoadedImage`."""
    sniffed = sniff_image_format(data)
    if sniffed is None or sniffed not in allowed_formats:
        raise UnsupportedMedia(
            "Unsupported image format; allowed: " + ", ".join(sorted(allowed_formats)),
            detected=sniffed,
        )
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            img: Image.Image = Image.open(io.BytesIO(data))
            img.format  # noqa: B018 - force header parse
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
        raise UnsupportedMedia("The image could not be decoded") from exc
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ResourceLimitExceeded("Image dimensions exceed the pixel limit") from exc

    if img.format != sniffed:
        raise UnsupportedMedia("Image content does not match its signature")
    width, height = img.size
    if width <= 0 or height <= 0:
        raise UnsupportedMedia("Image has invalid dimensions")
    if width * height > max_pixels:
        raise ResourceLimitExceeded(
            "Image dimensions exceed the pixel limit", pixels=width * height, limit=max_pixels
        )
    if getattr(img, "n_frames", 1) > 1 and sniffed in LOSSLESS_FORMATS:
        raise UnsupportedMedia("Animated or multi-frame images are not supported")

    # Pillow's truncation tolerance is a process-wide flag that other libraries flip on import
    # (WeasyPrint sets it True). Untrusted input must never be padded silently: force it off.
    ImageFile.LOAD_TRUNCATED_IMAGES = False
    try:
        img.load()
    except (OSError, SyntaxError, ValueError) as exc:
        raise UnsupportedMedia("The image data is truncated or corrupt") from exc

    notes: list[str] = []
    mode = img.mode
    icc = img.info.get("icc_profile")
    alpha: npt.NDArray[np.uint8] | None = None

    if mode == "P":
        if not allow_palette_conversion:
            raise UnsupportedMedia("Palette (indexed) images are not supported as covers")
        has_alpha = "transparency" in img.info
        img = img.convert("RGBA" if has_alpha else "RGB")
        notes.append("Palette image converted to true colour; output will be RGB(A) PNG.")
        mode_now = img.mode
    elif mode == "1":
        img = img.convert("L")
        notes.append("1-bit image converted to 8-bit grayscale.")
        mode_now = "L"
    elif mode in {"I;16", "I;16B", "I;16L", "I", "F"} or mode.startswith("I;"):
        raise UnsupportedMedia("16-bit and floating-point images are not supported yet")
    elif mode == "CMYK" or mode == "YCbCr":
        img = img.convert("RGB")
        notes.append(f"{mode} image converted to RGB.")
        mode_now = "RGB"
    else:
        mode_now = mode

    if mode_now == "RGBA":
        arr = np.asarray(img, dtype=np.uint8)
        pixels, alpha = arr[:, :, :3].copy(), arr[:, :, 3].copy()
    elif mode_now == "LA":
        arr = np.asarray(img, dtype=np.uint8)
        pixels, alpha = arr[:, :, :1].copy(), arr[:, :, 1].copy()
    elif mode_now == "RGB":
        pixels = np.asarray(img, dtype=np.uint8).copy()
    elif mode_now == "L":
        pixels = np.asarray(img, dtype=np.uint8)[:, :, None].copy()
    else:
        raise UnsupportedMedia("Unsupported image mode")

    return LoadedImage(pixels=pixels, alpha=alpha, format=sniffed, original_mode=mode,
                       icc_profile=icc if isinstance(icc, bytes) else None, warnings=notes)


def to_pil(image: LoadedImage) -> Image.Image:
    px = image.pixels
    if px.shape[2] == 1:
        base = px[:, :, 0]
        if image.alpha is not None:
            return Image.fromarray(np.dstack([base, image.alpha]), mode="LA")
        return Image.fromarray(base, mode="L")
    if image.alpha is not None:
        return Image.fromarray(np.dstack([px, image.alpha]), mode="RGBA")
    return Image.fromarray(px, mode="RGB")


def save_png(image: LoadedImage) -> bytes:
    """Encode losslessly as PNG. Ancillary text/EXIF chunks are not carried over."""
    buf = io.BytesIO()
    kwargs: dict[str, Any] = {"format": "PNG", "optimize": False, "compress_level": 6}
    if image.icc_profile:
        kwargs["icc_profile"] = image.icc_profile
    to_pil(image).save(buf, **kwargs)
    return buf.getvalue()


def array_to_png(pixels: npt.NDArray[np.uint8]) -> bytes:
    """Encode a raw H x W (x C) uint8 array as PNG (used for visual artefacts)."""
    buf = io.BytesIO()
    arr = pixels[:, :, 0] if pixels.ndim == 3 and pixels.shape[2] == 1 else pixels
    Image.fromarray(arr).save(buf, format="PNG")
    return buf.getvalue()
