"""Public landing page: visible without signing in, links to sign-in, signed-in users skip it.

Run: docker compose --profile e2e run --rm e2e python features_landing_test.py
"""

from __future__ import annotations

import re

from playwright.sync_api import expect, sync_playwright

from slice_test import BASE, OUT, login


def main() -> None:
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_context(viewport={"width": 1440, "height": 1000}).new_page()
        errors: list[str] = []
        page.on("console", lambda m: errors.append(m.text)
                if m.type == "error" and "status of 4" not in m.text else None)
        try:
            page.goto(f"{BASE}/")
            expect(page.get_by_role("heading", level=1)).to_contain_text("Hide, detect and prove")
            expect(page.get_by_role("heading", name="Forensic Tools")).to_be_visible()
            expect(page.get_by_role("heading", name="Tamper-evident audit log")).to_be_visible()
            page.screenshot(path=str(OUT / "ld-01-landing.png"), full_page=True)
            page.get_by_role("button", name="Switch to dark theme").click()
            page.screenshot(path=str(OUT / "ld-02-landing-dark.png"))
            page.get_by_test_id("landing-signin").click()
            expect(page).to_have_url(re.compile(r"/login$"))
            login(page, "operator")
            page.goto(f"{BASE}/")
            expect(page).to_have_url(re.compile(r"/dashboard$"))
            page.goto(f"{BASE}/settings")  # still guarded
            expect(page.get_by_role("heading", name="Not permitted")).to_be_visible()
            assert not errors, errors
        except Exception:
            page.screenshot(path=str(OUT / "LD-FAILURE.png"), full_page=True)
            raise
        finally:
            browser.close()
    print("E2E landing: PASSED")


if __name__ == "__main__":
    main()
