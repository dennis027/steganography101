"""Phase 3.5 end-to-end test: real browser against the running stack.

login → upload cover → capacity → embed encrypted text → download stego →
extract with the right password → wrong password fails cleanly → auditor
verifies the audit chain.

Run: docker compose --profile e2e run --rm e2e
"""

from __future__ import annotations

import os
import random
import struct
import zlib
from pathlib import Path

from playwright.sync_api import Page, expect, sync_playwright

BASE = os.environ.get("E2E_BASE_URL", "http://nginx:8080")
PASSWORD = os.environ.get("UMBRA_DEMO_PASSWORD", "Demo-Umbra-2026!")
OUT = Path(os.environ.get("E2E_ARTIFACTS", "/e2e/artifacts"))
OUT.mkdir(parents=True, exist_ok=True)
SECRET = "Package delivered to locker 42 at 06:00"
STEGO_PW = "e2e-Stego-Passphrase-9"


def write_png(path: Path, w: int = 320, h: int = 200) -> None:
    rnd = random.Random(7)
    rows = bytearray()
    for y in range(h):
        rows.append(0)
        for x in range(w):
            r = (x * 255 // w + rnd.randint(-6, 6)) % 256
            g = (y * 255 // h + rnd.randint(-6, 6)) % 256
            b = ((x + y) * 128 // (w + h) + rnd.randint(-6, 6)) % 256
            rows += bytes((r, g, b))

    def chunk(t: bytes, d: bytes) -> bytes:
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))

    data = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(rows), 9)) + chunk(b"IEND", b""))
    path.write_bytes(data)


def login(page: Page, username: str) -> None:
    page.goto(f"{BASE}/login")
    page.get_by_label("Username").fill(username)
    page.get_by_label("Password").fill(PASSWORD)
    page.get_by_role("button", name="Sign in").click()
    expect(page.get_by_role("heading", name="Dashboard")).to_be_visible()


def main() -> None:
    cover = OUT / "e2e-cover.png"
    write_png(cover)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1440, "height": 1000}, accept_downloads=True)
        page = ctx.new_page()
        try:
            run_flow(page, cover)
        except Exception:
            page.screenshot(path=str(OUT / "FAILURE.png"), full_page=True)
            raise
        finally:
            browser.close()
    print("E2E slice: PASSED")


def run_flow(page: Page, cover: Path) -> None:
    if True:
        errors: list[str] = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)

        # 1. login as operator
        login(page, "operator")
        page.screenshot(path=str(OUT / "01-dashboard.png"), full_page=True)
        expect(page.get_by_test_id("stat-ops")).to_be_visible()  # real aggregates, not placeholders

        # 2. embed encrypted text
        page.get_by_label("Modules").get_by_role("link", name="Image Steganography").click()
        expect(page.get_by_role("heading", name="Image Steganography")).to_be_visible()
        page.locator("app-dropzone").first.locator("input[type=file]").set_input_files(str(cover))
        page.get_by_label("Message").fill(SECRET)
        page.get_by_label("Password", exact=True).fill(STEGO_PW)
        page.get_by_label("Confirm password").fill(STEGO_PW)
        expect(page.get_by_text("Fits")).to_be_visible()
        page.screenshot(path=str(OUT / "02-embed-form.png"), full_page=True)
        page.get_by_role("button", name="Embed payload").click()
        expect(page.get_by_text("Stego image created")).to_be_visible(timeout=20000)
        expect(page.get_by_text("AES-256-GCM + Argon2id")).to_be_visible()
        page.screenshot(path=str(OUT / "03-embed-result.png"), full_page=True)
        with page.expect_download() as dl:
            page.get_by_role("link", name="Download stego PNG").click()
        stego = OUT / "e2e-stego.png"
        dl.value.save_as(str(stego))
        assert stego.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"

        # 3. extract with the right password
        page.get_by_label("Modules").get_by_role("link", name="Image Extraction").click()
        expect(page.get_by_role("heading", name="Image Extraction")).to_be_visible()
        page.locator("app-dropzone input[type=file]").set_input_files(str(stego))
        page.get_by_label("Password (if encrypted)").fill(STEGO_PW)
        page.get_by_role("button", name="Extract payload").click()
        expect(page.locator("pre.message")).to_have_text(SECRET, timeout=20000)
        expect(page.get_by_text("SHA-256 verified")).to_be_visible()
        page.screenshot(path=str(OUT / "04-extract-ok.png"), full_page=True)

        # 4. wrong password fails without revealing plaintext
        page.get_by_label("Password (if encrypted)").fill("not-the-password")
        page.get_by_role("button", name="Extract payload").click()
        expect(page.get_by_text("AUTHENTICATION_FAILED")).to_be_visible(timeout=20000)
        assert SECRET not in page.content()
        page.screenshot(path=str(OUT / "05-extract-wrong-password.png"), full_page=True)

        # 5. operator cannot open the audit log
        page.goto(f"{BASE}/audit")
        expect(page.get_by_role("heading", name="Not permitted")).to_be_visible()
        page.get_by_role("button", name="Sign out").click()

        # 6. auditor verifies the chain
        login(page, "auditor")
        page.get_by_label("Modules").get_by_role("link", name="Audit Log").click()
        expect(page.get_by_text("stego.embed").first).to_be_visible()
        page.get_by_role("button", name="Verify chain integrity").click()
        expect(page.get_by_text("Chain intact.")).to_be_visible()
        page.screenshot(path=str(OUT / "06-audit.png"), full_page=True)

        real_errors = [e for e in errors if "status of 4" not in e]
        assert not real_errors, real_errors


if __name__ == "__main__":
    main()
