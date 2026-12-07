"""CSV exports and record search end-to-end.

The investigator opens a case, registers evidence, exports the evidence register as CSV and finds
the item from the Ctrl K palette by number and by SHA-256 prefix. The auditor exports the audit
log, which includes that export; the operator exports their operations.

Run: docker compose --profile e2e run --rm e2e python features_export_search_test.py
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
import secrets
import struct
import zlib
from pathlib import Path

from phase10_test import open_case, register
from playwright.sync_api import Page, expect, sync_playwright
from slice_test import BASE, OUT, login, write_png


def read_csv(page: Page, test_id: str) -> list[list[str]]:
    with page.expect_download() as dl:
        page.get_by_test_id(test_id).click()
    body = Path(dl.value.path()).read_bytes().decode("utf-8-sig")
    return list(csv.reader(io.StringIO(body)))


def palette(page: Page, query: str):
    page.keyboard.press("Control+k")
    box = page.get_by_role("dialog", name="Search").get_by_role("combobox")
    box.fill(query)
    return box


def investigator(page: Page, sample: Path) -> str:
    login(page, "investigator")
    title = f"Export {secrets.token_hex(3)}"
    open_case(page, title)
    number = register(page, sample)
    rows = read_csv(page, "export-evidence")
    assert rows[0][:3] == ["evidence_number", "filename", "sha256"], rows[0]
    sha = hashlib.sha256(sample.read_bytes()).hexdigest()
    assert rows[1][0] == number and rows[1][2] == sha, rows[1]
    expect(page.get_by_role("status").filter(has_text="1 row exported.")).to_be_visible()

    palette(page, number)
    hit = page.get_by_test_id("hit-evidence")
    expect(hit).to_contain_text(number)
    page.screenshot(path=str(OUT / "es-01-palette.png"))
    page.keyboard.press("Enter")  # module list is empty for this query, so the record is first
    expect(page).to_have_url(re.compile(r"/evidence/[0-9a-f-]{36}$"))
    expect(page.get_by_test_id("registered-sha")).to_have_text(sha)

    palette(page, sha[:12])
    expect(page.get_by_test_id("hit-evidence")).to_contain_text(number)
    page.keyboard.press("Escape")
    palette(page, title.split()[1])
    expect(page.get_by_test_id("hit-case")).to_contain_text(title)
    page.keyboard.press("Escape")
    page.get_by_role("button", name="Sign out").click()
    return number


def auditor(page: Page) -> None:
    login(page, "auditor")
    page.goto(f"{BASE}/audit")
    page.get_by_label("Action prefix").fill("export.")
    page.get_by_role("button", name="Apply").click()
    rows = read_csv(page, "export-csv")
    assert rows[0][-1] == "entry_hash"
    actions = {(r[2], r[4]) for r in rows[1:]}
    assert ("investigator", "export.csv") in actions and ("auditor", "export.csv") in actions, actions
    page.get_by_role("button", name="Sign out").click()


def operator(page: Page) -> None:
    login(page, "operator")
    page.goto(f"{BASE}/operations")
    rows = read_csv(page, "export-csv")
    assert rows[0][:4] == ["created_at", "id", "kind", "status"]
    assert len(rows) > 1 and {r[6] for r in rows[1:]} == {"operator"}


def main() -> None:
    sample = OUT / "es-sample.png"
    write_png(sample)
    data = sample.read_bytes()
    iend = data.rindex(b"IEND") - 4
    t, d = b"tEXt", b"Comment\x00" + secrets.token_hex(8).encode()  # unique bytes, unique SHA-256
    chunk = struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    sample.write_bytes(data[:iend] + chunk + data[iend:])
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_context(viewport={"width": 1440, "height": 1000}, accept_downloads=True).new_page()
        errors: list[str] = []
        page.on("console", lambda m: errors.append(m.text)
                if m.type == "error" and "status of 4" not in m.text else None)
        try:
            investigator(page, sample)
            auditor(page)
            operator(page)
            assert not errors, errors
        except Exception:
            page.screenshot(path=str(OUT / "ES-FAILURE.png"), full_page=True)
            raise
        finally:
            browser.close()
    print("E2E exports & search: PASSED")


if __name__ == "__main__":
    main()
