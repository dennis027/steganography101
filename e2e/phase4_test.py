"""Phase 4 end-to-end: keyed algorithm embed + comparison dashboard in a real browser.

Run: docker compose --profile e2e run --rm e2e python phase4_test.py
"""

from __future__ import annotations

from playwright.sync_api import Page, expect, sync_playwright

from slice_test import OUT, login, write_png

KEYED_PW = "e2e-Keyed-Passphrase-4"


def keyed_embed_locks_encryption(page: Page, cover) -> None:  # type: ignore[no-untyped-def]
    page.goto(f"{page.url.split('/dashboard')[0]}/stego/embed")
    page.locator("app-dropzone input[type=file]").first.set_input_files(str(cover))
    page.get_by_label("Algorithm").select_option("image.lsb.random.v1")
    expect(page.get_by_text("Embedding positions are derived from the password")).to_be_visible()
    expect(page.get_by_label("Encrypt with AES-256-GCM", exact=False)).to_be_disabled()
    expect(page.get_by_label("Encrypt with AES-256-GCM", exact=False)).to_be_checked()
    page.get_by_label("Message").fill("keyed positions")
    page.get_by_label("Password", exact=True).fill(KEYED_PW)
    page.get_by_label("Confirm password").fill(KEYED_PW)
    page.get_by_role("button", name="Embed payload").click()
    expect(page.get_by_text("Stego image created")).to_be_visible(timeout=30_000)
    expect(page.get_by_text("image.lsb.random.v1 · marked")).to_be_visible()
    page.screenshot(path=str(OUT / "p4-01-keyed-embed.png"), full_page=True)


def compare_dashboard(page: Page, cover) -> None:  # type: ignore[no-untyped-def]
    page.get_by_role("link", name="Algorithm Comparison").click()
    expect(page.get_by_role("heading", name="Algorithm Comparison")).to_be_visible()
    page.locator("app-dropzone input[type=file]").set_input_files(str(cover))
    page.get_by_label("Password").fill(KEYED_PW)
    page.get_by_role("button", name="Compare").click()
    expect(page.get_by_role("heading", name="Where each algorithm changed the image")).to_be_visible(
        timeout=60_000)
    rows = page.locator("table.data tbody tr")  # 9 image algorithms (Phase 8 added luma QIM)
    expect(rows).to_have_count(9)
    # Low-capacity luma QIM honestly reports that the 360-byte message does not fit this cover.
    expect(rows.filter(has_text="image.dct.luma.qim.v1")).to_contain_text("DOES NOT FIT", ignore_case=True)
    expect(page.get_by_text("✓ SHA-256 verified")).to_have_count(8)
    expect(page.locator("figure img")).to_have_count(8)
    page.screenshot(path=str(OUT / "p4-02-compare.png"), full_page=True)


def main() -> None:
    cover = OUT / "e2e-cover.png"
    write_png(cover)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_context(viewport={"width": 1440, "height": 1000}).new_page()
        try:
            login(page, "operator")
            keyed_embed_locks_encryption(page, cover)
            compare_dashboard(page, cover)
        except Exception:
            page.screenshot(path=str(OUT / "P4-FAILURE.png"), full_page=True)
            raise
        finally:
            browser.close()
    print("E2E phase 4: PASSED")


if __name__ == "__main__":
    main()
