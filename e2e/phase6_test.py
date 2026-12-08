"""Phase 6 end-to-end: statistical steganalysis of a clean and an LSB-replaced image.

Run: docker compose --profile e2e run --rm e2e python phase6_test.py
"""

from __future__ import annotations

import random
import struct
import zlib
from pathlib import Path

from playwright.sync_api import Page, expect, sync_playwright

from slice_test import BASE, OUT, login


def write_png(path: Path, lsb_replace: bool, w: int = 256, h: int = 256) -> None:
    """Smooth, photo-like greyscale RGB; optionally with every LSB replaced by random bits."""
    rnd = random.Random(11)
    noise = random.Random(99)
    rows = bytearray()
    for y in range(h):
        rows.append(0)
        for x in range(w):
            base = 128 + 50 * ((x / w) - 0.5) + 30 * ((y / h) - 0.5)
            for c in range(3):
                v = int(round(base + 10 * c + rnd.gauss(0, 3)))
                v = max(0, min(255, v))
                if lsb_replace:
                    v = (v & 0xFE) | noise.getrandbits(1)
                rows.append(v)

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
                     + chunk(b"IDAT", zlib.compress(bytes(rows), 9)) + chunk(b"IEND", b""))


def analyse(page: Page, file: Path) -> str:
    page.goto(f"{BASE}/analysis")
    expect(page.get_by_role("heading", name="Steganalysis", exact=True)).to_be_visible()
    page.locator("app-dropzone input[type=file]").set_input_files(str(file))
    expect(page.get_by_text("Detected as")).to_be_visible()
    page.get_by_role("button", name="Analyse").click()
    verdict = page.get_by_test_id("verdict")
    expect(verdict).to_be_visible(timeout=60_000)
    expect(page.get_by_role("heading", name="Per-channel detectors")).to_be_visible()
    expect(page.get_by_role("img", name="Chi-square p-value", exact=False)).to_be_visible()
    expect(page.get_by_role("img", name="Histogram of sample values")).to_be_visible()
    expect(page.get_by_alt_text("Least-significant-bit plane of the image")).to_be_visible(timeout=10_000)
    expect(page.get_by_role("heading", name="Limitations")).to_be_visible()
    return verdict.inner_text().strip().upper()


def main() -> None:
    clean, dirty = OUT / "p6-clean.png", OUT / "p6-lsb.png"
    write_png(clean, False)
    write_png(dirty, True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_context(viewport={"width": 1440, "height": 1000}).new_page()
        errors: list[str] = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        try:
            login(page, "investigator")
            nav = page.get_by_role("navigation", name="Modules")
            expect(nav.get_by_role("link", name="Steganalysis", exact=True)).to_be_visible()
            v_clean = analyse(page, clean)
            page.screenshot(path=str(OUT / "p6-01-clean.png"), full_page=True)
            assert v_clean in ("NO EVIDENCE", "WEAK"), v_clean
            v_dirty = analyse(page, dirty)
            page.locator("app-histogram-chart svg").hover()
            expect(page.get_by_text("count", exact=False).first).to_be_visible()
            page.screenshot(path=str(OUT / "p6-02-lsb-replaced.png"), full_page=True)
            assert v_dirty in ("MODERATE", "STRONG"), v_dirty
            assert not errors, errors
        except Exception:
            page.screenshot(path=str(OUT / "P6-FAILURE.png"), full_page=True)
            raise
        finally:
            browser.close()
    print(f"E2E phase 6: PASSED (clean={v_clean}, lsb-replaced={v_dirty})")


if __name__ == "__main__":
    main()
