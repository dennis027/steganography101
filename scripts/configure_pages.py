#!/usr/bin/env python3
"""Prepare the built SPA for GitHub Pages.

    python3 scripts/configure_pages.py frontend/dist/frontend/browser https://umbra-api.onrender.com

* writes the API origin into <meta name="umbra-api">
* adds a Content-Security-Policy <meta> (Pages cannot send headers) that allows that API only
* copies index.html to 404.html so deep links such as /cases/12 load the app
* adds .nojekyll so files are served as built
"""

from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path
from urllib.parse import urlsplit


def api_origin(url: str) -> str:
    u = urlsplit(url.strip())
    if u.scheme != "https" or not u.hostname or u.username or u.password:
        raise SystemExit("The API URL must be https://host[:port], e.g. https://umbra-api.onrender.com")
    if not re.fullmatch(r"[A-Za-z0-9.-]+", u.hostname):
        raise SystemExit("The API host contains unexpected characters")
    return f"https://{u.hostname}" + (f":{u.port}" if u.port else "")


def csp(api: str) -> str:
    return "; ".join([
        "default-src 'self'",
        "script-src 'self'",
        "style-src 'self' 'unsafe-inline'",  # Angular component styles
        f"img-src 'self' blob: data: {api}",
        f"media-src 'self' blob: {api}",
        "font-src 'self' data:",
        f"connect-src 'self' {api}",
        "object-src 'none'",
        "base-uri 'self'",
        f"form-action 'self' {api}",
    ])


def main(out_dir: str, url: str) -> None:
    out = Path(out_dir)
    index = out / "index.html"
    html = index.read_text(encoding="utf-8")
    api = api_origin(url)
    html, n = re.subn(r'<meta name="umbra-api" content(="[^"]*")?>',
                      f'<meta name="umbra-api" content="{api}">', html, count=1)
    if n != 1:
        raise SystemExit('index.html has no <meta name="umbra-api"> tag')
    if "<script>" in html:
        raise SystemExit("index.html contains an inline script, which the CSP would block")
    charset = '<meta charset="utf-8">'
    if charset not in html:
        raise SystemExit("index.html has no <meta charset> tag")
    html = html.replace(charset, charset + f'\n  <meta http-equiv="Content-Security-Policy" content="{csp(api)}">'
                        '\n  <meta name="referrer" content="no-referrer">', 1)
    index.write_text(html, encoding="utf-8")
    shutil.copyfile(index, out / "404.html")
    (out / ".nojekyll").write_text("")
    print(f"GitHub Pages build ready: API {api}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    main(sys.argv[1], sys.argv[2])
