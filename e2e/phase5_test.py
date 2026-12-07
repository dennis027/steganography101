"""Phase 5 end-to-end: audio embed (keyed) → download → extract, in a real browser.

Run: docker compose --profile e2e run --rm e2e python phase5_test.py
"""

from __future__ import annotations

import math
import random
import struct
import wave
from pathlib import Path

from playwright.sync_api import Page, expect, sync_playwright

from slice_test import BASE, OUT, login

SECRET = "Drop point moved to pier 7"
PW = "e2e-Audio-Passphrase-5"


def write_wav(path: Path, seconds: float = 2.0, rate: int = 22050) -> None:
    rnd = random.Random(5)
    frames = bytearray()
    for i in range(int(seconds * rate)):
        t = i / rate
        for f in (330.0, 440.0):
            v = 0.3 * math.sin(2 * math.pi * f * t) + rnd.uniform(-0.01, 0.01)
            frames += struct.pack("<h", int(v * 32767))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes(frames))


def embed(page: Page, cover: Path) -> Path:
    page.get_by_role("navigation").get_by_role("link", name="Audio Steganography").click()
    expect(page.get_by_role("heading", name="Audio Steganography")).to_be_visible()
    page.locator("app-dropzone input[type=file]").first.set_input_files(str(cover))
    expect(page.get_by_text("2.00 s")).to_be_visible()  # waveform caption from the in-browser parser
    expect(page.get_by_text("bit/sample")).to_be_visible()  # audio capacity report
    page.get_by_label("Algorithm").select_option("audio.wav.lsb.random.v1")
    expect(page.get_by_label("Encrypt with AES-256-GCM", exact=False)).to_be_disabled()
    page.get_by_label("Message").fill(SECRET)
    page.get_by_label("Password", exact=True).fill(PW)
    page.get_by_label("Confirm password").fill(PW)
    page.get_by_role("button", name="Embed payload").click()
    expect(page.get_by_text("Stego audio created")).to_be_visible(timeout=30_000)
    expect(page.locator(".stat .label").get_by_text("SNR", exact=True)).to_be_visible()
    expect(page.get_by_text("Where samples changed")).to_be_visible(timeout=10_000)
    page.screenshot(path=str(OUT / "p5-01-audio-embed.png"), full_page=True)
    with page.expect_download() as dl:
        page.get_by_role("link", name="Download stego WAV").click()
    target = OUT / "p5-stego.wav"
    dl.value.save_as(target)
    assert target.read_bytes()[:4] == b"RIFF"
    return target


def extract(page: Page, stego: Path) -> None:
    page.goto(f"{BASE}/stego/audio/extract")
    expect(page.get_by_role("heading", name="Audio Extraction")).to_be_visible()
    page.locator("app-dropzone input[type=file]").set_input_files(str(stego))
    page.get_by_label("Password (if encrypted)").fill("wrong-password")
    page.get_by_role("button", name="Extract payload").click()
    expect(page.get_by_text("AUTHENTICATION_FAILED")).to_be_visible(timeout=20_000)
    page.get_by_label("Password (if encrypted)").fill(PW)
    page.get_by_role("button", name="Extract payload").click()
    expect(page.get_by_text(SECRET)).to_be_visible(timeout=20_000)
    expect(page.get_by_text("audio.wav.lsb.random.v1 · marked profile")).to_be_visible()
    page.screenshot(path=str(OUT / "p5-02-audio-extract.png"), full_page=True)


def main() -> None:
    cover = OUT / "e2e-cover.wav"
    write_wav(cover)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_context(viewport={"width": 1440, "height": 1000},
                                   accept_downloads=True).new_page()
        try:
            login(page, "operator")
            stego = embed(page, cover)
            extract(page, stego)
            # Investigators can extract audio but not embed.
            page.get_by_role("button", name="Sign out").click()
            login(page, "investigator")
            nav = page.get_by_role("navigation")
            expect(nav.get_by_role("link", name="Audio Extraction")).to_be_visible()
            expect(nav.get_by_role("link", name="Audio Steganography")).to_have_count(0)
        except Exception:
            page.screenshot(path=str(OUT / "P5-FAILURE.png"), full_page=True)
            raise
        finally:
            browser.close()
    print("E2E phase 5: PASSED")


if __name__ == "__main__":
    main()
