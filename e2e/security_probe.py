"""Phase 12 black-box security probe of the running stack, through the Nginx edge.

Checks what unit tests cannot see: the headers the edge really sends, cookie flags, CSRF
enforcement, error format, Host-header validation, and that deactivating a user ends a
session that is already open.

Run: docker compose --profile e2e run --rm e2e python security_probe.py
"""

from __future__ import annotations

import http.cookiejar
import json
import secrets
import urllib.error
import urllib.request
from typing import Any

from slice_test import BASE, PASSWORD

results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, info: str = "") -> None:
    results.append((name, ok, info))


class Client:
    def __init__(self) -> None:
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.csrf = ""

    def req(self, method: str, path: str, body: Any = None, headers: dict[str, str] | None = None,
            csrf: bool = True) -> tuple[int, Any, bytes]:
        data = json.dumps(body).encode() if body is not None else None
        h = {"Content-Type": "application/json", **(headers or {})}
        token = next((ck.value for ck in self.jar if ck.name == "csrftoken"), self.csrf)
        if csrf and token:
            h["X-CSRFToken"] = token  # read from the cookie, like the web client (rotated at login)
        r = urllib.request.Request(BASE + path, data=data, method=method, headers=h)
        try:
            with self.opener.open(r, timeout=30) as resp:
                return resp.status, resp.headers, resp.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()

    def login(self, username: str, password: str) -> tuple[int, Any]:
        _, _, b = self.req("GET", "/api/v1/auth/csrf")
        self.csrf = json.loads(b)["csrfToken"]
        status, headers, _ = self.req("POST", "/api/v1/auth/login",
                                      {"username": username, "password": password})
        return status, headers


def headers_and_errors() -> None:
    c = Client()
    status, h, _ = c.req("GET", "/")
    csp = h.get("Content-Security-Policy", "")
    directives = {d.split()[0]: d.split()[1:] for d in csp.split(";") if d.strip()}
    script = directives.get("script-src", [])
    check("CSP present on the app shell", bool(csp), csp[:60])
    check("CSP script-src is 'self' only (no inline, no eval)", script == ["'self'"], str(script))
    check("CSP frame-ancestors 'none'", directives.get("frame-ancestors") == ["'none'"])
    check("CSP object-src 'none'", directives.get("object-src") == ["'none'"])
    for k, v in {"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY",
                 "Referrer-Policy": "no-referrer", "Cross-Origin-Resource-Policy": "same-origin"}.items():
        check(f"{k}: {v}", h.get(k) == v, str(h.get(k)))
    check("Server header has no version", h.get("Server") == "nginx", str(h.get("Server")))

    status, h, b = c.req("GET", "/api/v1/auth/me")
    check("Anonymous API call refused", status in (401, 403), str(status))
    check("Errors are problem+json", h.get("Content-Type", "").startswith("application/problem+json"))
    check("API responses carry the CSP too", "default-src" in h.get("Content-Security-Policy", ""))

    status, h, b = c.req("GET", "/api/v1/definitely-not-here")
    check("Unknown API path: problem+json 404, no URLconf dump",
          status == 404 and b"URLconf" not in b and b"problem" in h.get("Content-Type", "").encode())

    status, _, b = c.req("TRACE", "/api/v1/auth/me")
    check("TRACE not allowed", status in (401, 403, 405), str(status))

    status, _, b = c.req("GET", "/api/schema/")
    check("OpenAPI schema needs sign-in", status in (401, 403), str(status))

    status, _, _ = c.req("GET", "/api/v1/auth/me", headers={"Host": "evil.example"})
    check("Unknown Host header rejected", status == 400, str(status))


def csrf_and_cookies() -> None:
    c = Client()
    c.req("GET", "/api/v1/auth/csrf")
    status, _, _ = c.req("POST", "/api/v1/auth/login", {"username": "admin", "password": PASSWORD},
                         csrf=False)
    check("Login without CSRF token refused", status == 403, str(status))
    status, h = c.login("admin", PASSWORD)
    check("Login with CSRF token works", status == 200, str(status))
    cookies = [v for k, v in h.items() if k.lower() == "set-cookie"]
    session = next((x for x in cookies if x.startswith("sessionid") or "session" in x.split("=")[0]), "")
    check("Session cookie is HttpOnly", "httponly" in session.lower(), session.split(";")[0][:12])
    check("Session cookie has SameSite", "samesite=" in session.lower())
    status, _, _ = c.req("POST", "/api/v1/cases", {"title": "x"}, csrf=False)
    check("State-changing call without CSRF refused", status == 403, str(status))


def deactivation_ends_sessions() -> None:
    admin = Client()
    admin.login("admin", PASSWORD)
    name, pw = f"probe-{secrets.token_hex(3)}", "Probe-" + secrets.token_urlsafe(12)
    status, _, b = admin.req("POST", "/api/v1/admin/users",
                             {"username": name, "roles": ["OPERATOR"], "password": pw})
    assert status == 201, (status, b[:300])
    uid = json.loads(b)["id"]
    user = Client()
    user.login(name, pw)
    before, _, _ = user.req("GET", "/api/v1/auth/me")
    admin.req("PATCH", f"/api/v1/admin/users/{uid}", {"is_active": False})
    after, _, _ = user.req("GET", "/api/v1/auth/me")
    check("Deactivation ends an open session", before == 200 and after in (401, 403),
          f"before={before} after={after}")
    status, _ = Client().login(name, pw)
    check("Deactivated user cannot sign in", status in (400, 401, 403), str(status))


def main() -> None:
    headers_and_errors()
    csrf_and_cookies()
    deactivation_ends_sessions()
    width = max(len(n) for n, _, _ in results)
    for name, ok, info in results:
        print(f"{'PASS' if ok else 'FAIL'}  {name:<{width}}  {info if not ok else ''}")
    failed = [n for n, ok, _ in results if not ok]
    assert not failed, failed
    print(f"Security probe: PASSED ({len(results)} checks)")


if __name__ == "__main__":
    main()
