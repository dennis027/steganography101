"""My Account end-to-end on a throwaway user: profile, generated passphrase, TOTP enrolment,
two-step sign-in (TOTP and recovery code), sessions and an API token used over Bearer auth.

Run: docker compose --profile e2e run --rm e2e python features_account_test.py
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
import struct
import time

from playwright.sync_api import Browser, Page, expect, sync_playwright
from slice_test import BASE, OUT, PASSWORD

API = f"{BASE}/api/v1"


def totp(secret_b32: str, at: float) -> str:
    key = base64.b32decode(secret_b32 + "=" * (-len(secret_b32) % 8))
    mac = hmac.new(key, struct.pack(">Q", int(at // 30)), hashlib.sha1).digest()
    off = mac[-1] & 0x0F
    return str((struct.unpack(">I", mac[off:off + 4])[0] & 0x7FFFFFFF) % 1_000_000).zfill(6)


def csrf(page: Page) -> dict[str, str]:
    page.request.get(f"{API}/auth/csrf")
    token = next(c["value"] for c in page.context.cookies() if c["name"] == "csrftoken")
    return {"X-CSRFToken": token, "Referer": BASE + "/"}


def create_user(browser: Browser, name: str) -> None:
    page = browser.new_context().new_page()
    page.goto(f"{BASE}/login")
    h = csrf(page)
    r = page.request.post(f"{API}/auth/login", data={"username": "admin", "password": PASSWORD}, headers=h)
    assert r.ok, r.text()
    r = page.request.post(f"{API}/admin/users", headers=csrf(page), data={
        "username": name, "full_name": "Acct Tester", "email": "", "roles": ["OPERATOR"],
        "password": PASSWORD})
    assert r.status == 201, r.text()
    page.context.close()


def sign_in(page: Page, name: str, password: str) -> None:
    page.goto(f"{BASE}/login")
    page.get_by_label("Username").fill(name)
    page.get_by_label("Password").fill(password)
    page.get_by_role("button", name="Sign in").click()


def run(browser: Browser) -> None:
    name = f"acct-{secrets.token_hex(3)}"
    create_user(browser, name)
    page = browser.new_context(viewport={"width": 1440, "height": 1000}).new_page()
    errors: list[str] = []
    page.on("console", lambda m: errors.append(m.text)
            if m.type == "error" and "status of 4" not in m.text else None)
    try:
        sign_in(page, name, PASSWORD)
        expect(page.get_by_role("heading", name="Dashboard")).to_be_visible()
        page.get_by_role("link", name="My Account").first.click()
        expect(page.get_by_role("heading", name="My Account")).to_be_visible()

        page.get_by_label("Full name").fill("Avery Account")
        page.get_by_role("button", name="Save profile").click()
        expect(page.get_by_role("status")).to_contain_text("Profile saved")
        expect(page.locator(".who strong")).to_have_text("Avery Account")

        page.get_by_role("tab", name="Password").click()
        page.get_by_label("Current password").fill(PASSWORD)
        page.get_by_test_id("generate").click()
        new_pw = page.get_by_label("New password").input_value()
        assert re.fullmatch(r"([a-zA-Z]{5}-){5}\d{2}", new_pw), new_pw
        expect(page.get_by_test_id("strength")).to_contain_text("Very strong")
        page.get_by_role("button", name="Change password").click()
        expect(page.get_by_role("status")).to_contain_text("Password changed")

        page.get_by_role("tab", name=re.compile("Two-factor")).click()
        page.get_by_role("button", name="Set up two-factor").click()
        secret = page.get_by_test_id("totp-secret").inner_text().replace(" ", "")
        page.get_by_test_id("totp-code").fill(totp(secret, time.time()))
        page.get_by_role("button", name="Turn on").click()
        expect(page.get_by_test_id("recovery-codes").locator("li")).to_have_count(10)
        codes = page.get_by_test_id("recovery-codes").locator("li").all_inner_texts()
        assert len(codes) == 10, codes
        page.screenshot(path=str(OUT / "ac-01-recovery.png"), full_page=True)
        page.get_by_role("button", name="I have saved them").click()

        page.get_by_role("tab", name="API tokens").click()
        page.get_by_label("Name").fill("e2e script")
        page.get_by_role("button", name="Create token").click()
        token = page.get_by_test_id("new-token").inner_text().strip()
        assert token.startswith("umb_")
        bare = browser.new_context()  # no session cookie: the token alone authenticates
        bearer = {"Authorization": f"Bearer {token}"}
        me = bare.request.get(f"{API}/auth/me", headers=bearer)
        assert me.ok and me.json()["username"] == name, me.status
        assert bare.request.get(f"{API}/auth/tokens", headers=bearer).status == 403
        bare.close()
        page.screenshot(path=str(OUT / "ac-02-tokens.png"), full_page=True)
        page.get_by_role("button", name="Sign out").click()

        # Two-step sign-in with the next time step (the enrolment code cannot be replayed).
        sign_in(page, name, new_pw)
        expect(page.get_by_role("heading", name="Two-step verification")).to_be_visible()
        page.get_by_label("Verification code").fill("000000")
        page.get_by_role("button", name="Verify").click()
        expect(page.get_by_role("alert")).to_contain_text("not valid")
        page.get_by_label("Verification code").fill(totp(secret, time.time() + 30))
        page.get_by_role("button", name="Verify").click()
        expect(page.get_by_role("heading", name="Dashboard")).to_be_visible()

        other = browser.new_context().new_page()
        sign_in(other, name, new_pw)
        other.get_by_label("Verification code").fill(codes[0])
        other.get_by_role("button", name="Verify").click()
        expect(other.get_by_role("heading", name="Dashboard")).to_be_visible()

        page.goto(f"{BASE}/account")
        page.get_by_role("tab", name="Sessions").click()
        expect(page.locator("table.data tbody tr")).to_have_count(2)
        page.get_by_role("button", name="Sign out other sessions").click()
        expect(page.get_by_role("status")).to_contain_text("1 other session signed out")
        other.reload()
        expect(other.get_by_role("heading", name="Sign in")).to_be_visible()
        page.screenshot(path=str(OUT / "ac-03-sessions.png"), full_page=True)
        assert not errors, errors
    except Exception:
        page.screenshot(path=str(OUT / "AC-FAILURE.png"), full_page=True)
        raise


def main() -> None:
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            run(browser)
        finally:
            browser.close()
    print("E2E my account: PASSED")


if __name__ == "__main__":
    main()
