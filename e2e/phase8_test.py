"""Phase 8 end-to-end: robustness matrix, and an ECC (container v2) embed → extract.

Run: docker compose --profile e2e run --rm e2e python phase8_test.py
"""

from __future__ import annotations

from playwright.sync_api import Page, expect, sync_playwright

from phase6_test import write_png
from slice_test import BASE, OUT, login


def matrix(page: Page, cover) -> None:
    page.get_by_role("navigation", name="Modules").get_by_role("link", name="Robustness Matrix").click()
    expect(page.get_by_role("heading", name="Robustness Matrix")).to_be_visible()
    page.locator("app-dropzone input[type=file]").set_input_files(str(cover))
    expect(page.get_by_label("Robust luma DCT QIM")).to_be_checked()
    page.get_by_role("button", name="Run matrix").click()
    lsb_jpeg = page.get_by_test_id("cell-image.lsb.sequential.v1-none-jpeg75")
    expect(lsb_jpeg).to_be_visible(timeout=120_000)
    expect(lsb_jpeg).to_contain_text("✗")
    expect(page.get_by_test_id("cell-image.dct.luma.qim.v1-none-jpeg75")).to_contain_text("✓")
    expect(page.get_by_test_id("cell-image.lsb.sequential.v1-high-impulse")).to_contain_text("✓")
    expect(page.get_by_test_id("cell-image.dct.qim.v1-high-crop")).to_contain_text("positions lost")
    # Headers line up with cells: first attack column is the lossless copy, last is the crop.
    expect(page.locator("th.att").first).to_contain_text("No processing")
    expect(page.locator("th.att").last).to_contain_text("Crop")
    expect(page.get_by_text("Error correction is not available for keyed algorithms.").first).to_be_visible()
    page.screenshot(path=str(OUT / "p8-01-matrix.png"), full_page=True)


def ecc_roundtrip(page: Page, cover) -> None:
    page.goto(f"{BASE}/stego/embed")
    page.locator("app-dropzone input[type=file]").first.set_input_files(str(cover))
    page.get_by_label("Algorithm").select_option("image.dct.luma.qim.v1")
    page.get_by_label("Encrypt with AES-256-GCM", exact=False).uncheck()
    page.get_by_label("Error correction (Reed–Solomon)").select_option("medium")
    page.get_by_label("Message").fill("Meet at the north gate")
    expect(page.get_by_text("Fits")).to_be_visible(timeout=20_000)
    page.get_by_role("button", name="Embed payload").click()
    expect(page.get_by_text("Stego image created")).to_be_visible(timeout=30_000)
    expect(page.get_by_text("Reed–Solomon, 32 parity bytes per codeword")).to_be_visible()
    with page.expect_download() as dl:
        page.get_by_role("link", name="Download stego PNG").click()
    stego = OUT / "p8-stego.png"
    dl.value.save_as(stego)
    page.goto(f"{BASE}/stego/extract")
    page.locator("app-dropzone input[type=file]").set_input_files(str(stego))
    page.get_by_role("button", name="Extract payload").click()
    expect(page.get_by_text("Meet at the north gate")).to_be_visible(timeout=20_000)
    expect(page.get_by_text("Container v2", exact=False)).to_be_visible()
    page.screenshot(path=str(OUT / "p8-02-ecc-extract.png"), full_page=True)


def main() -> None:
    cover = OUT / "p8-cover.png"
    write_png(cover, False, 384, 384)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_context(viewport={"width": 1600, "height": 1000},
                                   accept_downloads=True).new_page()
        errors: list[str] = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        try:
            login(page, "operator")
            matrix(page, cover)
            ecc_roundtrip(page, cover)
            assert not errors, errors
        except Exception:
            page.screenshot(path=str(OUT / "P8-FAILURE.png"), full_page=True)
            raise
        finally:
            browser.close()
    print("E2E phase 8: PASSED")


if __name__ == "__main__":
    main()
