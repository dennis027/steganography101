import io
import struct
import zlib

import numpy as np
import pytest
from PIL import Image

from tests.conftest import encode, natural_like
from umbra.core.errors import ResourceLimitExceeded, UnsupportedMedia
from umbra.image.io import load_image, save_png, sniff_image_format


@pytest.mark.req("FR-IMG-01")
@pytest.mark.parametrize("fmt", ["PNG", "BMP"])
def test_loads_rgb(fmt):
    arr = natural_like(10, 12)
    img = load_image(encode(arr, fmt))
    assert img.format == fmt
    assert img.pixels.shape == (10, 12, 3)
    assert np.array_equal(img.pixels, arr)


def test_grayscale():
    arr = natural_like(8, 8, 1)
    img = load_image(encode(arr))
    assert img.channels == 1 and img.channel_names == ["L"]


def test_rgba_alpha_kept_out_of_carrier():
    arr = np.dstack([natural_like(8, 8), np.full((8, 8), 200, np.uint8)])
    img = load_image(encode(arr))
    assert img.pixels.shape == (8, 8, 3)
    assert img.alpha is not None and (img.alpha == 200).all()
    back = load_image(save_png(img))
    assert np.array_equal(back.alpha, img.alpha)


@pytest.mark.req("FR-IMG-06")
def test_palette_converted_with_warning():
    data = encode(natural_like(8, 8), mode="P")
    img = load_image(data)
    assert img.original_mode == "P"
    assert any("Palette" in w for w in img.warnings)


@pytest.mark.req("FR-IMG-06")
def test_palette_rejected_when_disallowed():
    with pytest.raises(UnsupportedMedia):
        load_image(encode(natural_like(8, 8), mode="P"), allow_palette_conversion=False)


@pytest.mark.req("FR-IMG-06")
def test_16bit_rejected():
    buf = io.BytesIO()
    Image.fromarray(np.zeros((4, 4), dtype=np.uint16)).save(buf, format="PNG")
    with pytest.raises(UnsupportedMedia, match="16-bit"):
        load_image(buf.getvalue())


@pytest.mark.req("FR-IMG-01")
def test_jpeg_rejected_as_cover():
    with pytest.raises(UnsupportedMedia):
        load_image(encode(natural_like(8, 8), "JPEG"))


def test_jpeg_allowed_for_analysis():
    img = load_image(encode(natural_like(8, 8), "JPEG"), allowed_formats={"JPEG"})
    assert img.format == "JPEG"


def test_garbage_rejected():
    with pytest.raises(UnsupportedMedia):
        load_image(b"not an image at all")


def test_truncated_png_rejected():
    data = encode(natural_like(64, 64))
    with pytest.raises(UnsupportedMedia):
        load_image(data[: len(data) // 2])


def _png_header_only(w: int, h: int) -> bytes:
    """A PNG claiming huge dimensions with almost no data (decompression bomb shape)."""
    def chunk(t: bytes, d: bytes) -> bytes:
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    idat = zlib.compress(b"\x00" * 16)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


@pytest.mark.req("NFR-SEC-03")
def test_decompression_bomb_dimensions_rejected_before_decode():
    with pytest.raises(ResourceLimitExceeded):
        load_image(_png_header_only(100_000, 100_000))


def test_custom_pixel_limit():
    with pytest.raises(ResourceLimitExceeded):
        load_image(encode(natural_like(20, 20)), max_pixels=100)


def test_sniff():
    assert sniff_image_format(b"GIF89a....") == "GIF"
    assert sniff_image_format(b"RIFF\0\0\0\0WEBP") == "WEBP"
    assert sniff_image_format(b"II*\x00") == "TIFF"
    assert sniff_image_format(b"zzzz") is None


def test_one_bit_converted():
    buf = io.BytesIO()
    Image.fromarray(natural_like(8, 8, 1)[:, :, 0]).convert("1").save(buf, format="PNG")
    img = load_image(buf.getvalue())
    assert img.channels == 1 and img.warnings


def test_truncated_png_rejected_even_if_pillow_flag_was_flipped(monkeypatch):
    """Another library (WeasyPrint) may set LOAD_TRUNCATED_IMAGES=True globally."""
    from PIL import ImageFile

    monkeypatch.setattr(ImageFile, "LOAD_TRUNCATED_IMAGES", True)
    data = encode(natural_like(64, 64, 3, seed=1))[:300]
    with pytest.raises(UnsupportedMedia):
        load_image(data)
