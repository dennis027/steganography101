"""Embedding presets end-to-end: save the current settings, reload, apply, delete.

Run: docker compose --profile e2e run --rm e2e python features_presets_test.py
"""

from __future__ import annotations

import secrets

from playwright.sync_api import expect, sync_playwright
from slice_test import BASE, OUT, login


def main() -> None:
    name = f"E2E preset {secrets.token_hex(2)}"
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_context(viewport={"width": 1440, "height": 1000}).new_page()
        try:
            login(page, "operator")
            page.goto(f"{BASE}/stego/embed")
            ecc = page.locator("select[name=ecc]")
            ecc.select_option("high")
            page.get_by_test_id("preset-save").click()
            page.get_by_label("Preset name").fill(name)
            page.get_by_role("button", name="Save", exact=True).click()
            expect(page.get_by_role("status").filter(has_text="Saved preset")).to_be_visible()

            page.reload()
            expect(ecc).to_have_value("none")
            page.get_by_test_id("preset-select").select_option(label=name)
            expect(ecc).to_have_value("high")
            expect(page.get_by_role("status").filter(has_text="Passwords are never saved")).to_be_visible()
            page.screenshot(path=str(OUT / "pr-01-presets.png"), full_page=True)
            page.get_by_role("button", name=f"Delete preset {name}").click()
            expect(page.get_by_test_id("preset-select").locator("option", has_text=name)).to_have_count(0)
        except Exception:
            page.screenshot(path=str(OUT / "PR-FAILURE.png"), full_page=True)
            raise
        finally:
            browser.close()
    print("E2E presets: PASSED")


if __name__ == "__main__":
    main()
