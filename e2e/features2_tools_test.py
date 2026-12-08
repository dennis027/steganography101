"""Forensic Tools, second pack: file profile, JPEG analysis and audio spectrogram, end to end.

* A ZIP renamed to .jpg is flagged as an extension mismatch, and a URL inside it is listed as a
  notable string.
* A JPEG saved by libjpeg at quality 80 is read back as quality 80 with libjpeg tables.
* A WAV with an 18 kHz tone produces a spectrogram and the near-ultrasonic energy note.

Run: docker compose --profile e2e run --rm e2e python features2_tools_test.py
"""

from __future__ import annotations

import math
import struct
import zipfile
from pathlib import Path

from playwright.sync_api import Page, expect, sync_playwright
from slice_test import BASE, OUT, login

FIXTURES = Path(__file__).parent / "fixtures"


def build_zip(path: Path) -> None:
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("notes.txt", "exfil endpoint https://drop.example.test/upload token=abc123 " * 3)


def build_wav(path: Path, rate: int = 44100, seconds: float = 1.0, hz: float = 18000) -> None:
    n = int(rate * seconds)
    pcm = b"".join(struct.pack("<h", int(12000 * math.sin(2 * math.pi * hz * i / rate))) for i in range(n))
    path.write_bytes(b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVEfmt "
                     + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16)
                     + b"data" + struct.pack("<I", len(pcm)) + pcm)


def tab(page: Page, name: str) -> None:
    page.get_by_role("tab", name=name, exact=True).click()


def run(page: Page, path: Path) -> None:
    page.locator("app-dropzone input[type=file]").set_input_files(str(path))
    page.get_by_test_id("run-tool").click()


def main() -> None:
    disguised = OUT / "f2-holiday.jpg"
    build_zip(disguised)
    wav = OUT / "f2-tone.wav"
    build_wav(wav)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_context(viewport={"width": 1440, "height": 1100}).new_page()
        try:
            login(page, "investigator")
            page.goto(f"{BASE}/tools")

            tab(page, "File profile")
            run(page, disguised)
            result = page.get_by_test_id("tool-result")
            expect(page.get_by_test_id("type-badge")).to_have_text("extension mismatch", timeout=20_000)
            expect(result.get_by_role("heading", name="ZIP archive")).to_be_visible()
            expect(result.get_by_text("does not match the content")).to_be_visible()
            expect(page.get_by_test_id("strings-table")).to_contain_text("https://drop.example.test/upload")
            expect(result.get_by_role("img", name="Entropy per block")).to_be_visible()
            page.screenshot(path=str(OUT / "f2-01-profile.png"), full_page=True)

            tab(page, "JPEG")
            run(page, FIXTURES / "quality80.jpg")
            expect(result.get_by_role("heading", name="Estimated quality 80")).to_be_visible(timeout=20_000)
            expect(page.get_by_test_id("jpeg-tables")).to_have_text("libjpeg tables")
            expect(result.get_by_text("4:2:0")).to_be_visible()
            page.screenshot(path=str(OUT / "f2-02-jpeg.png"), full_page=True)

            tab(page, "Spectrogram")
            page.get_by_label("FFT size").select_option("512")
            run(page, wav)
            expect(page.get_by_test_id("spectrogram")).to_be_visible(timeout=30_000)
            expect(result.get_by_text("above 16 kHz, which most people cannot hear")).to_be_visible()
            expect(result.get_by_text("44,100 Hz")).to_be_visible()
            page.screenshot(path=str(OUT / "f2-03-spectrogram.png"), full_page=True)
        except Exception:
            page.screenshot(path=str(OUT / "F2T-FAILURE.png"), full_page=True)
            raise
        finally:
            browser.close()
    print("E2E tools pack 2: PASSED")


if __name__ == "__main__":
    main()
