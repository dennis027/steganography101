"""Notification centre end-to-end: a finished background job lands in the bell, opens its record
and is marked read.

Run: docker compose --profile e2e run --rm e2e python features_notify_test.py
"""

from __future__ import annotations

import re

from phase6_test import analyse, write_png
from playwright.sync_api import Page, expect, sync_playwright
from slice_test import OUT, login


def bell(page: Page):
    return page.get_by_role("button", name=re.compile(r"^Notifications"))


def run(page: Page) -> None:
    login(page, "investigator")
    bell(page).click()
    dialog = page.get_by_role("dialog", name="Notifications")
    expect(dialog).to_be_visible()
    mark = dialog.get_by_role("button", name="Mark all read")
    if mark.count():
        mark.click()
        expect(page.get_by_test_id("unread-count")).to_have_count(0)
    page.keyboard.press("Escape")

    sample = OUT / "nt-clean.png"
    write_png(sample, False)
    analyse(page, sample)
    page.reload()  # the bell polls every 30 s; a reload fetches immediately
    expect(page.get_by_test_id("unread-count")).to_have_text("1")
    bell(page).click()
    item = page.get_by_role("dialog", name="Notifications").get_by_role("button", name=re.compile("Image analysis completed"))
    expect(item.first).to_be_visible()
    page.screenshot(path=str(OUT / "nt-01-bell.png"))
    item.first.click()
    expect(page).to_have_url(re.compile(r"/operations/[0-9a-f-]{36}$"))
    expect(page.get_by_test_id("unread-count")).to_have_count(0)


def main() -> None:
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_context(viewport={"width": 1440, "height": 1000}).new_page()
        errors: list[str] = []
        page.on("console", lambda m: errors.append(m.text)
                if m.type == "error" and "status of 4" not in m.text else None)
        try:
            run(page)
            assert not errors, errors
        except Exception:
            page.screenshot(path=str(OUT / "NT-FAILURE.png"), full_page=True)
            raise
        finally:
            browser.close()
    print("E2E notifications: PASSED")


if __name__ == "__main__":
    main()
