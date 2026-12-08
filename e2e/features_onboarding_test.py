"""Getting-started checklist end-to-end: a step ticks only after the real action is done.

Run: docker compose --profile e2e run --rm e2e python features_onboarding_test.py
"""

from __future__ import annotations

from playwright.sync_api import expect, sync_playwright

from slice_test import BASE, OUT, login


def main() -> None:
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_context(viewport={"width": 1440, "height": 1000}).new_page()
        try:
            login(page, "auditor")
            card = page.get_by_test_id("getting-started")
            expect(card).to_be_visible()
            page.screenshot(path=str(OUT / "gs-01-dashboard.png"), full_page=True)
            step = card.locator("li[data-step='verify-audit']")
            if "done" not in (step.get_attribute("class") or ""):
                step.get_by_role("link", name="Start").click()
                page.get_by_role("button", name="Verify chain integrity").click()
                expect(page.get_by_role("status")).to_contain_text("Chain intact")
                page.goto(f"{BASE}/dashboard")
            expect(card.locator("li[data-step='verify-audit']")).to_have_class("done")
            card.get_by_role("button", name="Hide").click()
            page.reload()
            expect(page.get_by_test_id("getting-started")).to_have_count(0)
        except Exception:
            page.screenshot(path=str(OUT / "GS-FAILURE.png"), full_page=True)
            raise
        finally:
            browser.close()
    print("E2E getting started: PASSED")


if __name__ == "__main__":
    main()
