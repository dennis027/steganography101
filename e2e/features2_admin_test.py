"""System Health (admin) and Sign-in activity (any user), end to end.

* The admin opens System Health: every check renders, the worker answers, the queues are listed,
  and the overall badge shows a state. Other roles get the 403 page.
* After one failed and one successful sign-in, My Account > Sign-in activity lists both attempts,
  newest first, and the browser as a known device.

Run: docker compose --profile e2e run --rm e2e python features2_admin_test.py
"""

from __future__ import annotations

from playwright.sync_api import expect, sync_playwright
from slice_test import BASE, OUT, login

CHECKS = ("database", "redis", "workers", "scheduler", "storage", "operations", "evidence",
          "security", "audit")


def main() -> None:
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_context(viewport={"width": 1440, "height": 1200}).new_page()
        try:
            login(page, "admin")
            page.get_by_role("navigation", name="Modules").get_by_role("link", name="System Health").click()
            expect(page.get_by_role("heading", name="System Health")).to_be_visible()
            expect(page.get_by_test_id("health-overall")).to_be_visible(timeout=20_000)
            for name in CHECKS:
                expect(page.locator(f"[data-check={name}]")).to_be_visible()
            expect(page.locator("[data-check=workers]")).to_contain_text("worker(s) responding")
            expect(page.locator("[data-check=database]")).to_contain_text("PostgreSQL 16")
            expect(page.locator("[data-check=redis]").locator("td.mono", has_text="analysis")).to_be_visible()
            page.screenshot(path=str(OUT / "f2-20-health.png"), full_page=True)

            # Sign-in activity: a failed attempt, then a successful one, from a fresh context.
            ctx2 = browser.new_context(viewport={"width": 1440, "height": 1000})
            p2 = ctx2.new_page()
            p2.goto(f"{BASE}/login")
            p2.get_by_label("Username").fill("auditor")
            p2.get_by_label("Password").fill("definitely-wrong-password")
            p2.get_by_role("button", name="Sign in").click()
            expect(p2.get_by_role("alert")).to_be_visible()
            login(p2, "auditor")
            p2.goto(f"{BASE}/account?tab=activity")
            hist = p2.get_by_test_id("signin-history")
            expect(hist).to_be_visible(timeout=10_000)
            rows = hist.locator("tbody tr")
            expect(rows.nth(0)).to_contain_text("success")
            expect(rows.nth(1)).to_contain_text("failure")
            expect(hist).not_to_contain_text("definitely-wrong-password")
            expect(p2.get_by_test_id("device").first).to_contain_text("Headless Chrome on Linux")
            p2.screenshot(path=str(OUT / "f2-21-signins.png"), full_page=True)
            p2.goto(f"{BASE}/health")
            expect(p2.get_by_role("heading", name="Not permitted")).to_be_visible()
            ctx2.close()
        except Exception:
            page.screenshot(path=str(OUT / "F2A-FAILURE.png"), full_page=True)
            raise
        finally:
            browser.close()
    print("E2E admin pack 2: PASSED")


if __name__ == "__main__":
    main()
