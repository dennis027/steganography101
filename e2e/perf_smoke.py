"""Phase 12 performance smoke test against the running stack, through the Nginx edge.

It measures latency percentiles and throughput for the request types that dominate real use. It
is not a load test: rate limits (stego 30/min, login 10/min per user) cap what one account can
send, and the dev stack runs gunicorn with --reload. The numbers are a baseline for spotting
regressions.

Run: docker compose --profile e2e run --rm e2e python perf_smoke.py
"""

from __future__ import annotations

import json
import statistics
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from security_probe import Client
from slice_test import OUT, PASSWORD, write_png


def multipart(fields: dict[str, str], files: dict[str, tuple[str, bytes, str]]) -> tuple[bytes, str]:
    boundary = uuid.uuid4().hex
    parts = []
    for k, v in fields.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    for k, (name, data, ctype) in files.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"; filename="{name}"\r\n'
                     f"Content-Type: {ctype}\r\n\r\n".encode() + data + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def post_form(c: Client, path: str, fields: dict[str, str], files: dict[str, tuple[str, bytes, str]]):
    import urllib.error
    import urllib.request

    body, ctype = multipart(fields, files)
    token = next((ck.value for ck in c.jar if ck.name == "csrftoken"), "")
    r = urllib.request.Request(c_base() + path, data=body, method="POST",
                               headers={"Content-Type": ctype, "X-CSRFToken": token})
    try:
        with c.opener.open(r, timeout=120) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def c_base() -> str:
    from slice_test import BASE

    return BASE


def timed(fn, n: int, workers: int) -> dict[str, float]:
    lat: list[float] = []
    errors = 0

    def one(_: int) -> None:
        nonlocal errors
        t = time.perf_counter()
        ok = fn()
        lat.append((time.perf_counter() - t) * 1000)
        errors += 0 if ok else 1

    t0 = time.perf_counter()
    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(one, range(n)))
    wall = time.perf_counter() - t0
    lat.sort()
    return {"n": n, "workers": workers, "p50_ms": round(statistics.median(lat), 1),
            "p95_ms": round(lat[max(0, int(len(lat) * 0.95) - 1)], 1), "max_ms": round(lat[-1], 1),
            "req_per_s": round(n / wall, 1), "errors": errors}


def main() -> None:
    cover = OUT / "perf-cover.png"
    write_png(cover, 512, 512)
    data = Path(cover).read_bytes()
    admin, op = Client(), Client()
    admin.login("admin", PASSWORD)
    op.login("operator", PASSWORD)
    rows: dict[str, dict[str, float]] = {}

    rows["GET /auth/me"] = timed(lambda: op.req("GET", "/api/v1/auth/me")[0] == 200, 200, 8)
    rows["GET /dashboard (platform)"] = timed(
        lambda: admin.req("GET", "/api/v1/dashboard")[0] == 200, 40, 4)
    rows["GET /operations (page)"] = timed(
        lambda: op.req("GET", "/api/v1/operations")[0] == 200, 60, 4)

    stego_ids: list[str] = []

    def embed() -> bool:
        s, b = post_form(op, "/api/v1/stego/image/embed",
                         {"text": "x" * 1024, "password": "perf-Passphrase-1",
                          "algorithm": "image.lsb.random.v1"},
                         {"cover": ("cover.png", data, "image/png")})
        if s in (200, 201):
            stego_ids.append(json.loads(b)["stego_file"]["id"])
        return s in (200, 201)

    rows["POST embed 512² PNG, 1 KiB, Argon2id"] = timed(embed, 8, 2)
    stego = op.req("GET", f"/api/v1/files/{stego_ids[0]}/download")[2]

    def extract() -> bool:
        s, _ = post_form(op, "/api/v1/stego/image/extract", {"password": "perf-Passphrase-1"},
                         {"stego": ("stego.png", stego, "image/png")})
        return s == 200

    rows["POST extract (same)"] = timed(extract, 8, 2)

    width = max(map(len, rows))
    print(f"{'request':<{width}}  {'n':>4} {'conc':>4} {'p50 ms':>8} {'p95 ms':>8} {'max ms':>8} {'req/s':>7} err")
    for k, r in rows.items():
        print(f"{k:<{width}}  {r['n']:>4} {r['workers']:>4} {r['p50_ms']:>8} {r['p95_ms']:>8} "
              f"{r['max_ms']:>8} {r['req_per_s']:>7} {r['errors']}")
    (OUT / "perf-smoke.json").write_text(json.dumps(rows, indent=2))
    assert all(r["errors"] == 0 for r in rows.values()), rows
    print("Perf smoke: PASSED")


if __name__ == "__main__":
    main()
