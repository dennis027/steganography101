"""Batch steganalysis end-to-end: a clean image, an LSB-replaced image and a non-media file go into
one batch; the bad file is rejected, the others are analysed, the replaced image ranks first and
one notification arrives.

Run: docker compose --profile e2e run --rm e2e python features_batch_test.py
"""

from __future__ import annotations

import re

from phase6_test import write_png
from playwright.sync_api import expect, sync_playwright
from slice_test import OUT, login


def main() -> None:
    clean, dirty, junk = OUT / "bt-clean.png", OUT / "bt-lsb.png", OUT / "bt-notes.txt"
    write_png(clean, False)
    write_png(dirty, True)
    junk.write_text("just some notes, not an image")
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_context(viewport={"width": 1440, "height": 1000}).new_page()
        errors: list[str] = []
        page.on("console", lambda m: errors.append(m.text)
                if m.type == "error" and "status of 4" not in m.text else None)
        try:
            login(page, "investigator")
            page.get_by_role("navigation").get_by_role("link", name="Batch Steganalysis").click()
            page.get_by_label("Batch name (optional)").fill("E2E batch")
            page.get_by_test_id("batch-files").set_input_files([str(clean), str(dirty), str(junk)])
            page.get_by_test_id("batch-start").click()
            expect(page).to_have_url(re.compile(r"/analysis/batch/[0-9a-f-]{36}$"), timeout=30_000)
            expect(page.get_by_test_id("batch-status")).to_have_text("SUCCEEDED", timeout=90_000)
            rows = page.get_by_test_id("batch-table").locator("tbody tr")
            expect(rows).to_have_count(2)
            expect(rows.first).to_contain_text("bt-lsb.png")
            expect(rows.first).to_contain_text("Strong indication")
            expect(page.get_by_test_id("batch-flagged")).to_have_text("1")
            page.screenshot(path=str(OUT / "bt-01-results.png"), full_page=True)
            page.reload()
            bell = page.get_by_role("button", name=re.compile(r"^Notifications"))
            bell.click()
            expect(page.get_by_role("dialog", name="Notifications")).to_contain_text("Batch scan completed")
            assert not errors, errors
        except Exception:
            page.screenshot(path=str(OUT / "BT-FAILURE.png"), full_page=True)
            raise
        finally:
            browser.close()
    print("E2E batch: PASSED")


if __name__ == "__main__":
    main()
