"""Forensic toolkit: metadata, lossless scrub, ELA, bit planes, hidden data, diff."""

import io
import zipfile

import numpy as np
import pytest
from PIL import Image

from umbra.core.errors import InvalidParameter, UnsupportedMedia
from umbra.forensics import toolkit as tk


def photo(fmt="JPEG", gps=True, size=(64, 48)) -> bytes:
    rng = np.random.default_rng(1)
    y, x = np.mgrid[0:size[1], 0:size[0]]
    arr = np.stack([(x * 4) % 256, (y * 5) % 256, (x + y) % 256], -1).astype(np.uint8)
    arr = np.clip(arr.astype(int) + rng.integers(-3, 4, arr.shape), 0, 255).astype(np.uint8)
    img = Image.fromarray(arr)
    exif = Image.Exif()
    exif[0x010F] = "UmbraCam"          # Make
    exif[0x0110] = "Model X"           # Model
    exif[0x0131] = "PhotoEditor 9"     # Software
    if gps:
        exif[0x8825] = {1: "S", 2: (1.0, 17.0, 30.0), 3: "E", 4: (36.0, 49.0, 12.0)}
    buf = io.BytesIO()
    if fmt == "PNG":
        from PIL.PngImagePlugin import PngInfo
        info = PngInfo()
        info.add_text("Author", "Jane Doe")
        info.add_text("Comment", "secret project")
        img.save(buf, "PNG", pnginfo=info, exif=exif)
    else:
        img.save(buf, "JPEG", quality=92, exif=exif, comment=b"hello")
    return buf.getvalue()


def zip_bytes() -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("hidden.txt", "the payload")
    return b.getvalue()


def test_metadata_reads_exif_and_gps():
    m = tk.metadata(photo())
    assert m["format"] == "JPEG" and m["exif"]["Make"] == "UmbraCam"
    assert m["location"] == {"latitude": -1.291667, "longitude": 36.82}
    assert any(f["level"] == "high" for f in m["findings"])


def test_metadata_png_text_chunks():
    m = tk.metadata(photo("PNG", gps=False))
    assert m["text"]["Author"] == "Jane Doe" and m["location"] is None


def test_scrub_jpeg_is_lossless_and_removes_metadata():
    src = photo()
    out, fmt, removed = tk.scrub(src + b"TRAILING-SECRET")
    assert fmt == "JPEG" and any("APP1" in r for r in removed) and any("after EOI" in r for r in removed)
    a = np.asarray(Image.open(io.BytesIO(src)))
    b = np.asarray(Image.open(io.BytesIO(out)))
    assert np.array_equal(a, b)  # pixel data untouched: no re-encoding
    m = tk.metadata(out)
    assert not m["exif"] and m["location"] is None and b"TRAILING" not in out


def test_scrub_png_keeps_pixels_drops_text():
    src = photo("PNG")
    out, fmt, removed = tk.scrub(src)
    assert fmt == "PNG" and "tEXt" in removed
    assert np.array_equal(np.asarray(Image.open(io.BytesIO(src))), np.asarray(Image.open(io.BytesIO(out))))
    assert tk.metadata(out)["text"] == {}


def test_scrub_rejects_non_images():
    with pytest.raises(UnsupportedMedia):
        tk.scrub(b"%PDF-1.7 nope")


def test_ela_highlights_pasted_region():
    base = Image.open(io.BytesIO(photo(gps=False, size=(128, 128)))).convert("RGB")
    arr = np.asarray(base).copy()
    arr[40:80, 40:80] = np.random.default_rng(3).integers(0, 255, (40, 40, 3))  # uncompressed paste
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, "PNG")
    r = tk.ela(buf.getvalue(), quality=90)
    vis = np.asarray(Image.open(io.BytesIO(r["png"])))[:, :, 0].astype(float)
    assert vis[45:75, 45:75].mean() > 2 * vis[:30, :30].mean()
    assert r["notes"]  # non-JPEG source note
    with pytest.raises(InvalidParameter):
        tk.ela(buf.getvalue(), quality=20)


def test_bit_plane_matches_numpy():
    src = photo("PNG", gps=False)
    r = tk.bit_plane(src, "G", 0)
    arr = np.asarray(Image.open(io.BytesIO(src)).convert("RGB"))
    plane = np.asarray(Image.open(io.BytesIO(r["png"])))[:, :, 0] // 255
    assert np.array_equal(plane, arr[:, :, 1] & 1)
    assert r["channels"] == ["R", "G", "B"]
    with pytest.raises(InvalidParameter):
        tk.bit_plane(src, "A", 0)


def test_scan_finds_appended_zip_and_carves_it():
    img = photo("PNG", gps=False)
    z = zip_bytes()
    r = tk.scan_hidden(img + z)
    trailing = [f for f in r["findings"] if f["where"] == "trailing"]
    assert trailing and trailing[0]["offset"] == len(img)
    assert [f["offset"] for f in r["findings"]].count(len(img)) == 1  # not double-reported
    assert "ZIP" in trailing[0]["label"]
    zf = trailing[0]
    carved = tk.carve(img + z, zf["offset"], zf["length"])
    assert zipfile.ZipFile(io.BytesIO(carved)).read("hidden.txt") == b"the payload"
    assert tk.scan_hidden(img)["findings"] == []
    with pytest.raises(InvalidParameter):
        tk.carve(img, len(img) - 2, 10)


def test_scan_jpeg_trailing_after_eoi():
    j = photo()
    r = tk.scan_hidden(j + b"PK\x03\x04hidden")
    assert r["structural_end"] == len(j)
    assert any(f["where"] == "trailing" for f in r["findings"])


def test_image_diff():
    a = photo("PNG", gps=False)
    arr = np.asarray(Image.open(io.BytesIO(a)).convert("RGB")).copy()
    arr[5, 7, 0] ^= 1
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, "PNG")
    r = tk.image_diff(a, buf.getvalue())
    assert r["changed_pixels"] == 1 and r["max_diff"] == 1 and not r["identical"]
    assert tk.image_diff(a, a)["identical"] and tk.image_diff(a, a)["psnr_db"] is None
    small = io.BytesIO()
    Image.fromarray(arr[:10, :10]).save(small, "PNG")
    with pytest.raises(InvalidParameter):
        tk.image_diff(a, small.getvalue())
