"""Phase 11 end-to-end: the dashboard (real aggregates, chart, table view) and System Settings
(user creation, role changes, deactivation, password reset, last-admin guard, effective limits).

Run: docker compose --profile e2e run --rm e2e python phase11_test.py
"""

from __future__ import annotations

import secrets

from playwright.sync_api import Page, expect, sync_playwright

from slice_test import BASE, OUT, login

NEW_PW = "E2e-Settings-Passw0rd!"


def dashboard_operator(page: Page) -> None:
    login(page, "operator")
    expect(page.get_by_test_id("scope")).to_have_text("Your own activity")
    expect(page.get_by_test_id("daily-chart")).to_be_visible()
    page.get_by_test_id("daily-chart").locator("rect.hit").last.hover()
    expect(page.get_by_test_id("chart-tip")).to_contain_text("Completed")
    page.screenshot(path=str(OUT / "p11-01-dashboard-operator.png"), full_page=True)
    page.get_by_role("button", name="Table", exact=True).click()
    expect(page.get_by_test_id("daily-table").locator("tbody tr")).to_have_count(14)
    nav = page.get_by_role("navigation")
    expect(nav.get_by_role("link", name="System Settings")).to_have_count(0)
    page.goto(f"{BASE}/settings")
    expect(page.get_by_role("heading", name="Not permitted")).to_be_visible()
    page.get_by_role("button", name="Sign out").click()


def settings_admin(page: Page) -> str:
    login(page, "admin")
    expect(page.get_by_test_id("scope")).to_have_text("Platform-wide figures")
    expect(page.get_by_test_id("stat-cases")).to_be_visible()
    page.screenshot(path=str(OUT / "p11-02-dashboard-admin.png"), full_page=True)

    page.get_by_role("navigation").get_by_role("link", name="System Settings").click()
    expect(page.get_by_role("heading", name="System Settings")).to_be_visible()
    name = f"e2e-{secrets.token_hex(3)}"
    form = page.get_by_test_id("new-user")
    form.get_by_label("Username").fill(name)
    form.get_by_label("Full name").fill("E2E Analyst")
    form.get_by_label("Operator").check()
    form.get_by_label("Initial password").fill("short")
    form.get_by_role("button", name="Create user").click()
    expect(page.get_by_role("alert")).to_contain_text("policy")
    form.get_by_label("Initial password").fill(NEW_PW)
    form.get_by_role("button", name="Create user").click()
    expect(page.get_by_role("status")).to_contain_text(f"Created {name}")

    row = page.locator(f"tr[data-user='{name}']")
    expect(row).to_contain_text("Operator")
    row.get_by_role("button", name="Roles").click()
    row.get_by_label("Investigator").check()
    row.get_by_role("button", name="Save roles").click()
    expect(row).to_contain_text("Investigator")

    row.get_by_role("button", name="Deactivate").click()
    expect(row).to_contain_text("Inactive")
    row.get_by_role("button", name="Reactivate").click()
    expect(row).to_contain_text("Active")

    row.get_by_role("button", name="Password").click()
    row.get_by_label("New password").fill(NEW_PW + "x")
    row.get_by_role("button", name="Set").click()
    expect(page.get_by_role("status")).to_contain_text(f"Password set for {name}")

    me = page.locator("tr[data-user='admin']")
    me.get_by_role("button", name="Deactivate").click()
    expect(page.get_by_role("alert")).to_contain_text("last active administrator")
    expect(me).to_contain_text("Active")
    page.screenshot(path=str(OUT / "p11-03-settings-users.png"), full_page=True)

    page.get_by_role("tab", name="Limits & system").click()
    expect(page.get_by_test_id("limits")).to_contain_text("UMBRA_MAX_IMAGE_BYTES")
    expect(page.get_by_text("ffmpeg available")).to_be_visible()
    page.screenshot(path=str(OUT / "p11-04-settings-system.png"), full_page=True)
    page.get_by_role("button", name="Sign out").click()
    return name


def new_user_signs_in(page: Page, name: str) -> None:
    page.goto(f"{BASE}/login")
    page.get_by_label("Username").fill(name)
    page.get_by_label("Password").fill(NEW_PW + "x")
    page.get_by_role("button", name="Sign in").click()
    expect(page.get_by_role("heading", name="Dashboard")).to_be_visible()
    nav = page.get_by_role("navigation")
    expect(nav.get_by_role("link", name="Cases & Evidence")).to_be_visible()  # investigator role
    expect(nav.get_by_role("link", name="Image Steganography")).to_be_visible()  # operator role


def main() -> None:
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_context(viewport={"width": 1440, "height": 1000}).new_page()
        errors: list[str] = []
        page.on("console", lambda m: errors.append(m.text)
                if m.type == "error" and "status of 4" not in m.text else None)
        try:
            dashboard_operator(page)
            name = settings_admin(page)
            new_user_signs_in(page, name)
            assert not errors, errors
        except Exception:
            page.screenshot(path=str(OUT / "P11-FAILURE.png"), full_page=True)
            raise
        finally:
            browser.close()
    print("E2E phase 11: PASSED")


if __name__ == "__main__":
    main()
