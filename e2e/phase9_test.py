"""Phase 9 end-to-end: video embed (keyed LSB → FFV1 MKV) and extraction in a real browser.

The cover is an uncompressed AVI written here in pure Python (no ffmpeg needed in the E2E image),
which also exercises the AVI demuxer and the rawvideo decoder on the server.

Run: docker compose --profile e2e run --rm e2e python phase9_test.py
"""

from __future__ import annotations

import random
import struct
from pathlib import Path

from playwright.sync_api import Page, expect, sync_playwright

from slice_test import BASE, OUT, login

SECRET = "Frame 42 carries the rendezvous point."
PW = "e2e-Video-Passphrase-9"
W, H, N, FPS = 96, 64, 24, 12


def write_avi(path: Path) -> None:
    """Minimal RIFF AVI: one 24-bit BI_RGB (bottom-up BGR) video stream, with an idx1 index."""
    rnd = random.Random(9)
    frames = []
    for i in range(N):
        rows = []
        for y in range(H - 1, -1, -1):  # bottom-up
            row = bytearray()
            for x in range(W):
                v = (x * 2 + y * 3 + i * 5) % 256
                row += bytes(((255 - v + rnd.randint(-4, 4)) % 256, (v + 60) % 256, v))  # B, G, R
            rows.append(bytes(row))
        frames.append(b"".join(rows))
    size = W * H * 3

    def chunk(fourcc: bytes, data: bytes) -> bytes:
        return fourcc + struct.pack("<I", len(data)) + data + (b"\0" if len(data) % 2 else b"")

    def lst(kind: bytes, data: bytes) -> bytes:
        return b"LIST" + struct.pack("<I", len(data) + 4) + kind + data

    avih = struct.pack("<10I4I", 1_000_000 // FPS, size * FPS, 0, 0x10, N, 0, 1, size, W, H, 0, 0, 0, 0)
    strh = b"vids" + b"DIB " + struct.pack("<IHHIIIIIIiI4h", 0, 0, 0, 0, 1, FPS, 0, N, size, -1, 0,
                                           0, 0, W, H)
    strf = struct.pack("<IiiHHIIiiII", 40, W, H, 1, 24, 0, size, 0, 0, 0, 0)
    hdrl = lst(b"hdrl", chunk(b"avih", avih) + lst(b"strl", chunk(b"strh", strh) + chunk(b"strf", strf)))
    movi_body = b""
    index = b""
    for f in frames:
        index += b"00db" + struct.pack("<III", 0x10, 4 + len(movi_body), len(f))
        movi_body += chunk(b"00db", f)
    body = b"AVI " + hdrl + lst(b"movi", movi_body) + chunk(b"idx1", index)
    path.write_bytes(b"RIFF" + struct.pack("<I", len(body)) + body)


def embed(page: Page, cover: Path) -> Path:
    page.get_by_role("navigation").get_by_role("link", name="Video Steganography").click()
    expect(page.get_by_role("heading", name="Video Steganography")).to_be_visible()
    page.locator("app-dropzone input[type=file]").first.set_input_files(str(cover))
    info = page.get_by_test_id("video-info")
    expect(info).to_contain_text(f"{N} × {W}×{H} at {FPS}/1 fps", timeout=30_000)
    expect(info).to_contain_text("rawvideo in avi")
    expect(page.locator("app-capacity-meter")).to_contain_text(f"{N} frames × {W} × {H}")
    page.get_by_label("Algorithm").select_option("video.ffv1.lsb.random.v1")
    page.get_by_label("Message").fill(SECRET)
    page.get_by_label("Password", exact=True).fill(PW)
    page.get_by_label("Confirm password").fill(PW)
    page.get_by_role("button", name="Embed payload").click()
    expect(page.get_by_text("Stego video created")).to_be_visible(timeout=60_000)
    expect(page.locator(".stat .label").get_by_text("Frames changed", exact=True)).to_be_visible()
    page.screenshot(path=str(OUT / "p9-01-video-embed.png"), full_page=True)
    with page.expect_download() as dl:
        page.get_by_role("link", name="Download stego MKV").click()
    target = OUT / "p9-stego.mkv"
    dl.value.save_as(target)
    assert target.read_bytes()[:4] == b"\x1aE\xdf\xa3", "output must be Matroska"
    return target


def extract(page: Page, stego: Path) -> None:
    page.goto(f"{BASE}/stego/video/extract")
    expect(page.get_by_role("heading", name="Video Extraction")).to_be_visible()
    page.locator("app-dropzone input[type=file]").first.set_input_files(str(stego))
    page.get_by_label("Password (if encrypted)").fill(PW)
    page.get_by_role("button", name="Extract payload").click()
    expect(page.get_by_text(SECRET)).to_be_visible(timeout=30_000)
    expect(page.get_by_text("video.ffv1.lsb.random.v1 · marked profile")).to_be_visible()
    page.screenshot(path=str(OUT / "p9-02-video-extract.png"), full_page=True)


def main() -> None:
    cover = OUT / "p9-cover.avi"
    write_avi(cover)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_context(viewport={"width": 1440, "height": 1000},
                                   accept_downloads=True).new_page()
        errors: list[str] = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        try:
            login(page, "operator")
            stego = embed(page, cover)
            extract(page, stego)
            page.get_by_role("button", name="Sign out").click()
            login(page, "investigator")
            nav = page.get_by_role("navigation")
            expect(nav.get_by_role("link", name="Video Extraction")).to_be_visible()
            expect(nav.get_by_role("link", name="Video Steganography")).to_have_count(0)
            assert not errors, errors
        except Exception:
            page.screenshot(path=str(OUT / "P9-FAILURE.png"), full_page=True)
            raise
        finally:
            browser.close()
    print("E2E phase 9: PASSED")


if __name__ == "__main__":
    main()
