"""Phase 7 end-to-end: ML classification of a clean image and a DWT-QIM stego image.

Run: docker compose --profile e2e run --rm e2e python phase7_test.py
"""

from __future__ import annotations

import random
import string

from playwright.sync_api import Page, expect, sync_playwright

from phase6_test import write_png
from slice_test import BASE, OUT, login


def make_stego(page: Page, cover_path) -> bytes:
    """Embed through the API as the operator (no compression, ~80 % of DWT capacity)."""
    csrf = next(c["value"] for c in page.context.cookies() if c["name"] == "csrftoken")
    headers = {"X-CSRFToken": csrf, "Referer": f"{BASE}/"}
    cover = {"name": "cover.png", "mimeType": "image/png", "buffer": cover_path.read_bytes()}
    cap = page.request.post(f"{BASE}/api/v1/stego/image/capacity", headers=headers, multipart={
        "cover": cover, "algorithm": "image.dwt.haar.qim.v1"}).json()["capacity"]
    n = int(cap["usable_bytes"] * 0.8)
    text = "".join(random.Random(7).choices(string.ascii_letters + string.digits, k=n))
    r = page.request.post(f"{BASE}/api/v1/stego/image/embed", headers=headers, multipart={
        "cover": cover, "algorithm": "image.dwt.haar.qim.v1", "text": text, "compress": "false"})
    assert r.ok, r.text()
    stego_id = r.json()["stego_file"]["id"]
    return page.request.get(f"{BASE}/api/v1/files/{stego_id}/download").body()


def classify(page: Page, path) -> tuple[str, float]:
    page.goto(f"{BASE}/ml")
    expect(page.get_by_role("heading", name="ML Analysis")).to_be_visible()
    expect(page.get_by_text("SHA-256 pinned")).to_be_visible()
    page.locator("app-dropzone input[type=file]").set_input_files(str(path))
    page.get_by_role("button", name="Classify").click()
    prob = page.get_by_test_id("ml-probability")
    expect(prob).to_be_visible(timeout=60_000)
    expect(page.get_by_role("heading", name="What drove the score")).to_be_visible()
    expect(page.get_by_text("QIM lattice")).to_be_visible()
    return page.get_by_test_id("ml-label").inner_text().strip().lower(), float(
        prob.inner_text().replace("%", "").strip())


def main() -> None:
    clean, stego = OUT / "p7-clean.png", OUT / "p7-stego.png"
    write_png(clean, False)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_context(viewport={"width": 1440, "height": 1000}).new_page()
        errors: list[str] = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        try:
            login(page, "operator")
            nav = page.get_by_role("navigation", name="Modules")
            expect(nav.get_by_role("link", name="ML Analysis")).to_have_count(0)  # investigator-only
            stego.write_bytes(make_stego(page, clean))
            page.get_by_role("button", name="Sign out").click()
            login(page, "investigator")
            expect(nav.get_by_role("link", name="ML Analysis")).to_be_visible()
            l_clean, p_clean = classify(page, clean)
            page.screenshot(path=str(OUT / "p7-01-clean.png"), full_page=True)
            l_stego, p_stego = classify(page, stego)
            page.screenshot(path=str(OUT / "p7-02-stego.png"), full_page=True)
            assert l_stego == "above threshold", (l_stego, p_stego)
            assert p_stego > p_clean, (p_clean, p_stego)
            assert not errors, errors
        except Exception:
            page.screenshot(path=str(OUT / "P7-FAILURE.png"), full_page=True)
            raise
        finally:
            browser.close()
    print(f"E2E phase 7: PASSED (clean {p_clean} % {l_clean}; DWT-QIM stego {p_stego} % {l_stego})")


if __name__ == "__main__":
    main()
