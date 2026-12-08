"""Forensic Tools and Text Steganography end-to-end.

Builds a PNG with a tEXt "Author" chunk and a ZIP appended after IEND, then:
metadata finds the author; hidden-data finds and carves the ZIP; scrub downloads a clean copy;
diff proves the clean copy is pixel-identical; hashes match Python's hashlib; ELA and bit planes
render. Text stego: the operator hides a message, the investigator reveals it.

Run: docker compose --profile e2e run --rm e2e python features_tools_test.py
"""

from __future__ import annotations

import hashlib
import re
import struct
import zlib
from pathlib import Path

from playwright.sync_api import Page, expect, sync_playwright
from slice_test import BASE, OUT, login, write_png

ZIP = b"PK\x03\x04" + b"\x14\x00" + b"\x00" * 24 + b"hidden.txt" + b"secret contents" * 4
TEXT_SECRET = "Meet at the north gate at 07:15"
TEXT_PW = "e2e-Text-Passphrase-4"


def build_suspect(path: Path) -> None:
    write_png(path)
    data = path.read_bytes()
    iend = data.rindex(b"IEND") - 4
    t = b"tEXt"
    d = b"Author\x00Jane Example"
    chunk = struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    path.write_bytes(data[:iend] + chunk + data[iend:] + ZIP)


def tab(page: Page, name: str) -> None:
    page.get_by_role("tab", name=name, exact=True).click()


def drop(page: Page, file: Path, index: int = 0) -> None:
    page.locator("app-dropzone input[type=file]").nth(index).set_input_files(str(file))


def tools(page: Page, suspect: Path) -> None:
    login(page, "investigator")
    page.get_by_role("navigation").get_by_role("link", name="Forensic Tools").click()
    expect(page.get_by_role("heading", name="Forensic Tools")).to_be_visible()
    result = page.get_by_test_id("tool-result")
    run = page.get_by_test_id("run-tool")

    drop(page, suspect)
    run.click()
    expect(result).to_contain_text("Jane Example")
    page.screenshot(path=str(OUT / "ft-01-metadata.png"), full_page=True)

    tab(page, "Hidden data")
    drop(page, suspect)
    run.click()
    expect(result).to_contain_text("Hidden or appended content found.")
    expect(result).to_contain_text("trailing")
    with page.expect_download() as dl:
        result.get_by_role("button", name="Carve").first.click()
    carved = Path(dl.value.path()).read_bytes()
    assert carved == ZIP, (len(carved), carved[:8])
    page.screenshot(path=str(OUT / "ft-02-hidden.png"), full_page=True)

    tab(page, "Scrub")
    drop(page, suspect)
    with page.expect_download() as dl:
        run.click()
    clean = OUT / "ft-clean.png"
    dl.value.save_as(str(clean))
    expect(result).to_contain_text("Removed")
    cdata = clean.read_bytes()
    assert b"Jane Example" not in cdata and b"PK\x03\x04" not in cdata

    tab(page, "Diff")
    drop(page, suspect, 0)
    drop(page, clean, 1)
    run.click()
    expect(result).to_contain_text("Pixel-identical")

    tab(page, "ELA")
    drop(page, suspect)
    run.click()
    expect(result.get_by_role("img", name="Error level analysis map")).to_be_visible()

    tab(page, "Bit planes")
    drop(page, suspect)
    run.click()
    expect(result.get_by_role("img", name="Bit plane 0 of channel R")).to_be_visible()
    page.screenshot(path=str(OUT / "ft-03-bitplane.png"), full_page=True)

    tab(page, "Hashes")
    drop(page, suspect)
    run.click()
    raw = suspect.read_bytes()
    expect(page.get_by_test_id("hash-md5")).to_have_text(hashlib.md5(raw).hexdigest())
    expect(page.get_by_test_id("hash-sha256")).to_have_text(hashlib.sha256(raw).hexdigest())
    page.get_by_label("Compare with a known hash").fill(hashlib.sha256(raw).hexdigest())
    expect(page.get_by_test_id("hash-match")).to_contain_text("Matches SHA256")
    page.screenshot(path=str(OUT / "ft-04-hashes.png"), full_page=True)
    page.get_by_role("button", name="Sign out").click()


def text_stego(page: Page) -> str:
    login(page, "operator")
    page.get_by_role("navigation").get_by_role("link", name="Text Steganography").click()
    page.get_by_test_id("cover").fill("Thanks for the update, see you tomorrow.")
    page.get_by_test_id("message").fill(TEXT_SECRET)
    page.get_by_label("Password (recommended)").fill(TEXT_PW)
    page.get_by_test_id("hide").click()
    stego = page.get_by_test_id("stego-text")
    expect(stego).to_be_visible()
    value = stego.input_value()
    assert re.sub("[\u200b\u200c\u200d\u2060]", "", value) == "Thanks for the update, see you tomorrow."
    # Plain-HTTP origin (no Clipboard API): Copy must still work, invisible characters included.
    page.get_by_role("button", name="Copy to clipboard").click()
    expect(page.get_by_role("button", name="Copied")).to_be_visible()
    expect(page.get_by_test_id("copy-failed")).to_have_count(0)
    page.get_by_test_id("cover").fill("")
    page.get_by_test_id("cover").focus()
    page.keyboard.press("Control+V")
    assert page.get_by_test_id("cover").input_value() == value, "clipboard lost the zero-width characters"
    page.screenshot(path=str(OUT / "ft-05-text-embed.png"), full_page=True)
    page.get_by_role("button", name="Sign out").click()
    return value


def text_reveal(page: Page, value: str) -> None:
    login(page, "investigator")
    page.goto(f"{BASE}/stego/text")
    expect(page.get_by_role("tab", name="Hide")).to_have_count(0)
    page.get_by_test_id("suspect").fill(value)
    expect(page.get_by_test_id("zw-count")).not_to_have_text(re.compile(r"^\s*0 zero-width"))
    page.get_by_label("Password (if one was used)").fill("wrong-password-123")
    page.get_by_test_id("reveal").click()
    expect(page.get_by_role("alert")).to_be_visible()
    page.get_by_label("Password (if one was used)").fill(TEXT_PW)
    page.get_by_test_id("reveal").click()
    expect(page.get_by_test_id("revealed")).to_have_text(TEXT_SECRET)
    page.screenshot(path=str(OUT / "ft-06-text-reveal.png"), full_page=True)


def main() -> None:
    suspect = OUT / "ft-suspect.png"
    build_suspect(suspect)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_context(viewport={"width": 1440, "height": 1000}, accept_downloads=True).new_page()
        errors: list[str] = []
        page.on("console", lambda m: errors.append(m.text)
                if m.type == "error" and "status of 4" not in m.text else None)
        try:
            tools(page, suspect)
            text_reveal(page, text_stego(page))
            assert not errors, errors
        except Exception:
            page.screenshot(path=str(OUT / "FT-FAILURE.png"), full_page=True)
            raise
        finally:
            browser.close()
    print("E2E forensic tools: PASSED")


if __name__ == "__main__":
    main()
