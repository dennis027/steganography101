"""Phase 10 end-to-end: case → evidence → in-place analysis → findings → PDF/JSON report → custody.

Run: docker compose --profile e2e run --rm e2e python phase10_test.py
"""

from __future__ import annotations

import hashlib
import json
import time

from playwright.sync_api import Page, expect, sync_playwright

from phase6_test import write_png
from slice_test import BASE, OUT, login


def open_case(page: Page, title: str) -> str:
    page.get_by_role("navigation", name="Modules").get_by_role("link", name="Cases & Evidence").click()
    expect(page.get_by_role("heading", name="Cases & Evidence")).to_be_visible()
    page.get_by_label("Title").fill(title)
    page.get_by_label("Description").fill("E2E: suspected exfiltration through images posted to a forum.")
    page.get_by_role("button", name="Open case").click()
    expect(page.get_by_role("heading", name=title)).to_be_visible()
    expect(page.get_by_test_id("case-status")).to_have_text("Open")
    return page.url


def register(page: Page, path) -> str:
    page.locator("app-dropzone input[type=file]").set_input_files(str(path))
    page.get_by_label("Source and acquisition").fill("Downloaded from forum thread #4411 by the E2E suite")
    page.get_by_role("button", name="Register").click()
    link = page.locator("a[data-testid^='ev-EV-']").first
    expect(link).to_be_visible(timeout=20_000)
    return link.inner_text().strip()


def analyse_and_verify(page: Page, sha: str) -> None:
    page.locator("a[data-testid^='ev-EV-']").first.click()
    expect(page.get_by_test_id("registered-sha")).to_have_text(sha)
    expect(page.get_by_test_id("integrity")).to_have_text("VERIFIED")
    page.get_by_role("button", name="Statistical").click()
    expect(page.get_by_test_id("result-ANALYZE_IMAGE")).to_contain_text("Strong", timeout=60_000)
    page.get_by_role("button", name="Verify integrity").click()
    custody = page.get_by_test_id("custody")
    expect(custody).to_contain_text("Integrity verified")
    for step in ("Registered", "Analysed"):
        expect(custody).to_contain_text(step)
    expect(page.get_by_text("hash consistent across")).to_be_visible()
    page.screenshot(path=str(OUT / "p10-01-evidence.png"), full_page=True)


def findings(page: Page, case_url: str) -> None:
    page.goto(case_url)
    page.get_by_role("tab", name="Findings").click()
    page.get_by_role("radio", name="Automated result").click()
    sel = page.get_by_label("Analysis cited")
    sel.select_option(index=1)
    page.get_by_label("Finding", exact=True).fill("Chi-square, RS and SPA agree on LSB replacement.")
    page.get_by_role("button", name="Record finding").click()
    expect(page.get_by_text("Chi-square, RS and SPA agree")).to_be_visible()

    page.get_by_role("radio", name="Interpretation").click()
    page.get_by_label("Finding", exact=True).fill("The image contains a hidden message.")
    page.get_by_role("button", name="Record finding").click()
    first = page.locator("article.finding", has_text="The image contains a hidden message.")
    expect(first).to_be_visible()
    first.get_by_role("button", name="Correct").click()
    page.get_by_label("Finding", exact=True).fill(
        "The image very likely carries LSB-embedded data; the content has not been recovered.")
    page.get_by_role("button", name="Record correction").click()
    corrected = page.locator("article.finding", has_text="very likely carries")
    expect(corrected).to_be_visible()
    expect(corrected.get_by_text("1 earlier version")).to_be_visible()
    expect(page.locator("article.finding", has_text="The image contains a hidden message.")).to_have_count(1)
    corrected.get_by_text("1 earlier version").click()
    page.screenshot(path=str(OUT / "p10-02-findings.png"), full_page=True)


def report(page: Page, sha: str) -> None:
    page.get_by_role("tab", name="Reports").click()
    page.get_by_label("Analyst conclusion").fill("Strong statistical evidence of LSB embedding. Payload not recovered.")
    page.get_by_role("button", name="Generate PDF + JSON").click()
    card = page.locator("article[data-testid^='report-RPT-']").first
    pdf_link = card.get_by_role("link", name="PDF")
    expect(pdf_link).to_be_visible(timeout=60_000)
    pdf = page.request.get(BASE + pdf_link.get_attribute("href")).body()
    raw = page.request.get(BASE + card.get_by_role("link", name="JSON").get_attribute("href")).body()
    assert pdf[:5] == b"%PDF-", pdf[:20]
    expect(card).to_contain_text(hashlib.sha256(pdf).hexdigest())
    expect(card).to_contain_text(hashlib.sha256(raw).hexdigest())
    doc = json.loads(raw)
    assert doc["evidence"][0]["registered_sha256"] == doc["evidence"][0]["sha256_at_report"] == sha
    assert doc["findings"]["superseded"] and len(doc["findings"]["current"]) == 2
    assert doc["audit"]["chain_valid"]
    (OUT / "p10-report.pdf").write_bytes(pdf)
    page.screenshot(path=str(OUT / "p10-03-report.png"), full_page=True)


def auditor_is_read_only(page: Page, title: str) -> None:
    page.get_by_role("button", name="Sign out").click()
    login(page, "auditor")
    page.goto(f"{BASE}/cases")
    page.locator("tr", has_text=title).first.click()
    expect(page.get_by_text("oversight · read-only")).to_be_visible()
    expect(page.get_by_role("button", name="Register")).to_have_count(0)
    page.locator("a[data-testid^='ev-EV-']").first.click()
    expect(page.get_by_role("button", name="Verify integrity")).to_be_visible()
    expect(page.get_by_role("link", name="Download original")).to_have_count(0)
    expect(page.get_by_test_id("custody")).to_contain_text("Included in report")


def main() -> None:
    evidence = OUT / "p10-evidence.png"
    write_png(evidence, True)
    sha = hashlib.sha256(evidence.read_bytes()).hexdigest()
    title = f"E2E harbour leak {int(time.time())}"
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_context(viewport={"width": 1440, "height": 1000}).new_page()
        errors: list[str] = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        try:
            login(page, "operator")
            nav = page.get_by_role("navigation", name="Modules")
            expect(nav.get_by_role("link", name="Cases & Evidence")).to_have_count(0)
            page.get_by_role("button", name="Sign out").click()
            login(page, "investigator")
            case_url = open_case(page, title)
            number = register(page, evidence)
            assert number.startswith("EV-"), number
            analyse_and_verify(page, sha)
            findings(page, case_url)
            report(page, sha)
            auditor_is_read_only(page, title)
            assert not errors, errors
        except Exception:
            page.screenshot(path=str(OUT / "P10-FAILURE.png"), full_page=True)
            raise
        finally:
            browser.close()
    print(f"E2E phase 10: PASSED ({number}, report verified, custody complete)")


if __name__ == "__main__":
    main()
