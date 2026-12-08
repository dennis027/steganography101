"""Case features end to end: hash-set match, tasks, discussion, timeline, export bundle, My tasks.

1. The investigator creates a known-bad hash set and imports the SHA-256 of a file.
2. Opens a case and registers that file: the register and the evidence page flag the match.
3. Adds a task due today assigned to themself; it appears under "My open tasks" on the dashboard.
4. Posts a comment, marks the task done, and sees all of it in the timeline.
5. Downloads the export bundle with originals and checks every line of SHA256SUMS.

Run: docker compose --profile e2e run --rm e2e python features2_cases_test.py
"""

from __future__ import annotations

import datetime as dt
import hashlib
import io
import secrets
import zipfile

from phase6_test import write_png
from phase10_test import open_case, register
from playwright.sync_api import expect, sync_playwright
from slice_test import BASE, OUT, login


def main() -> None:
    tag = secrets.token_hex(3)
    evidence = OUT / f"f2-seized-{tag}.png"
    write_png(evidence, False)
    # Unique bytes per run, so earlier runs' hash sets do not also match this file.
    evidence.write_bytes(evidence.read_bytes() + f"run-{tag}".encode())
    sha = hashlib.sha256(evidence.read_bytes()).hexdigest()
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1440, "height": 1100}, accept_downloads=True)
        page = ctx.new_page()
        try:
            login(page, "investigator")

            # 1. Hash set
            page.goto(f"{BASE}/hashsets")
            page.get_by_test_id("hs-name").fill(f"E2E seized tools {tag}")
            page.get_by_test_id("hs-category").select_option("KNOWN_BAD")
            page.get_by_test_id("hs-create").click()
            page.get_by_test_id("hs-paste").fill(f"# seized\n{sha}  stego dropper {tag}\nnot-a-hash\n")
            expect(page.get_by_text("1 SHA-256 line detected")).to_be_visible()
            page.get_by_test_id("hs-import").click()
            expect(page.get_by_test_id("hs-import-result")).to_contain_text("Added 1")
            expect(page.get_by_test_id("hs-import-result")).to_contain_text("invalid 1")
            expect(page.get_by_test_id("hs-count")).to_have_text("1")
            page.screenshot(path=str(OUT / "f2-10-hashset.png"), full_page=True)

            # 2. Case and matching evidence
            open_case(page, f"E2E collaboration {tag}")
            case_url = page.url
            number = register(page, evidence)
            expect(page.locator("tr", has=page.get_by_test_id(f"ev-{number}")).get_by_text("hash match")).to_be_visible()
            page.get_by_test_id(f"ev-{number}").click()
            expect(page.get_by_test_id("hashset-match")).to_contain_text(f"E2E seized tools {tag}")
            expect(page.get_by_test_id("hashset-match")).to_contain_text(f"stego dropper {tag}")
            page.goto(case_url)

            # 3. Task due today, assigned to self
            page.get_by_role("tab", name="Tasks").click()
            page.get_by_test_id("task-title").fill(f"Carve trailing data {tag}")
            page.get_by_test_id("task-assignee").select_option("investigator")
            page.get_by_label("Due date").fill(dt.date.today().isoformat())
            page.get_by_test_id("task-create").click()
            item = page.get_by_test_id("task-list").locator("li", has_text=f"Carve trailing data {tag}")
            expect(item).to_contain_text("due today")
            page.goto(f"{BASE}/dashboard")
            expect(page.get_by_test_id("my-tasks")).to_contain_text(f"Carve trailing data {tag}")
            page.get_by_test_id("my-tasks").get_by_role("link", name=f"Carve trailing data {tag}").click()
            expect(page.get_by_test_id("task-list")).to_be_visible()  # lands on the Tasks tab

            # 4. Discussion, completion and timeline
            page.get_by_role("tab", name="Discussion").click()
            page.get_by_test_id("comment-input").fill(f"Hash-set hit on {number}; carving next. {tag}")
            page.get_by_test_id("comment-post").click()
            expect(page.get_by_test_id("comments")).to_contain_text(f"carving next. {tag}")
            page.get_by_role("tab", name="Tasks").click()
            page.get_by_test_id("task-status-0").select_option("DONE")
            page.get_by_role("tab", name="Done").click()
            expect(page.get_by_test_id("task-list")).to_contain_text(f"Carve trailing data {tag}")
            page.get_by_role("tab", name="Timeline").click()
            tl = page.get_by_test_id("timeline").first
            expect(tl).to_contain_text(f"Task done: Carve trailing data {tag}")
            expect(page.get_by_text(f"{number} matches hash set E2E seized tools {tag}")).to_be_visible()
            page.get_by_role("button", name="Discussion").click()
            expect(page.get_by_test_id("timeline")).to_have_count(1)
            expect(page.get_by_test_id("timeline")).to_contain_text("Comment")
            page.screenshot(path=str(OUT / "f2-11-timeline.png"), full_page=True)

            # 5. Export bundle with originals
            page.get_by_label("include originals").check()
            with page.expect_download() as dl:
                page.get_by_test_id("case-bundle").click()
            data = open(dl.value.path(), "rb").read()
            z = zipfile.ZipFile(io.BytesIO(data))
            root = z.namelist()[0].split("/")[0]
            sums = z.read(f"{root}/SHA256SUMS").decode().splitlines()
            assert len(sums) >= 10, sums
            for line in sums:
                digest, name = line.split("  ", 1)
                assert hashlib.sha256(z.read(f"{root}/{name}")).hexdigest() == digest, name
            originals = [n for n in z.namelist() if "/originals/" in n]
            assert len(originals) == 1 and hashlib.sha256(z.read(originals[0])).hexdigest() == sha
            assert f"carving next. {tag}" in z.read(f"{root}/discussion.json").decode()
        except Exception:
            page.screenshot(path=str(OUT / "F2C-FAILURE.png"), full_page=True)
            raise
        finally:
            browser.close()
    print("E2E case features pack 2: PASSED")


if __name__ == "__main__":
    main()
