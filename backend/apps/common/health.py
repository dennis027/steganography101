"""Administrator health report: live checks of every moving part, with plain-language status.

Each check returns ``ok``, ``warn`` or ``error`` with a one-line summary and the measured values.
Checks are independent: one failing (for example Redis down) never hides the others.
"""

from __future__ import annotations

import platform
import shutil
import time
from collections.abc import Callable
from datetime import timedelta
from typing import Any

from django.conf import settings
from django.db import connection
from django.db.models import Count, Q, Sum
from django.utils import timezone

from . import heartbeat

QUEUES = ("analysis", "media", "ml", "celery")
QUEUE_WARN = 50
STUCK_AFTER = timedelta(minutes=15)


def _check(name: str, fn: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    t0 = time.perf_counter()
    try:
        out = fn()
    except Exception as exc:  # noqa: BLE001 - reported, never raised
        out = {"status": "error", "summary": f"Check failed: {type(exc).__name__}", "details": {}}
    out["name"] = name
    out["latency_ms"] = round((time.perf_counter() - t0) * 1000, 1)
    return out


def _database() -> dict[str, Any]:
    with connection.cursor() as cur:
        t0 = time.perf_counter()
        cur.execute("SELECT 1")
        ping = (time.perf_counter() - t0) * 1000
        cur.execute("SELECT current_setting('server_version'), pg_database_size(current_database())")
        version, size = cur.fetchone()
        cur.execute("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()")
        (conns,) = cur.fetchone()
    status = "ok" if ping < 50 else "warn"
    return {"status": status, "summary": f"PostgreSQL {version} · {ping:.1f} ms",
            "details": {"version": version, "size_bytes": int(size), "connections": int(conns),
                        "ping_ms": round(ping, 2)}}


def _redis() -> dict[str, Any]:
    import redis
    from django.core.cache import cache

    t0 = time.perf_counter()
    cache.set("health:probe", "1", 10)
    ok = cache.get("health:probe") == "1"
    ping = (time.perf_counter() - t0) * 1000
    r = redis.Redis.from_url(settings.CELERY_BROKER_URL, socket_timeout=1, socket_connect_timeout=1)
    info = r.info("memory")
    clients = r.info("clients").get("connected_clients")
    depths = {q: int(r.llen(q)) for q in QUEUES}
    busy = {q: n for q, n in depths.items() if n >= QUEUE_WARN}
    status = "error" if not ok else ("warn" if busy else "ok")
    summary = ("Cache read-back failed" if not ok else
               f"{sum(depths.values())} job(s) waiting" + (f"; backlog in {', '.join(busy)}" if busy else ""))
    return {"status": status, "summary": summary,
            "details": {"queues": depths, "used_memory_bytes": int(info.get("used_memory", 0)),
                        "clients": clients, "cache_roundtrip_ms": round(ping, 2)}}


def _workers() -> dict[str, Any]:
    from config.celery import app

    replies = app.control.ping(timeout=1.0) or []
    names = sorted(n for r in replies for n in r)
    if not names:
        return {"status": "error", "summary": "No background worker answered",
                "details": {"workers": []}}
    return {"status": "ok", "summary": f"{len(names)} worker(s) responding",
            "details": {"workers": names}}


def _scheduler() -> dict[str, Any]:
    now = timezone.now()
    jobs, worst = [], "ok"
    for entry in getattr(settings, "CELERY_BEAT_SCHEDULE", {}).values():
        task, interval = entry["task"], float(entry["schedule"])
        last = heartbeat.last(task)
        if last is None:
            state, note = "warn", "no run recorded yet"
        else:
            age = (now - last["at"]).total_seconds()
            if age > 2 * interval + 300:
                state, note = "error", "overdue"
            elif not last["ok"]:
                state, note = "warn", "last run failed"
            else:
                state, note = "ok", "on schedule"
        worst = max(worst, state, key=("ok", "warn", "error").index)
        jobs.append({"task": task, "interval_seconds": int(interval), "status": state, "note": note,
                     "last_run": last["at"] if last else None})
    bad = [j["task"] for j in jobs if j["status"] != "ok"]
    return {"status": worst,
            "summary": "All scheduled jobs on time" if not bad else f"Check: {', '.join(bad)}",
            "details": {"jobs": jobs}}


def _storage() -> dict[str, Any]:
    from apps.media_store.models import StoredFile

    root = settings.UMBRA_STORE_ROOT
    root.mkdir(parents=True, exist_ok=True)
    du = shutil.disk_usage(root)
    free = du.free / du.total if du.total else 0
    agg = StoredFile.objects.filter(purged_at__isnull=True).aggregate(n=Count("id"),
                                                                      b=Sum("size_bytes"))
    by_role = {r["role"]: {"files": r["n"], "bytes": int(r["b"] or 0)} for r in
               StoredFile.objects.filter(purged_at__isnull=True).values("role")
               .annotate(n=Count("id"), b=Sum("size_bytes"))}
    status = "error" if free < 0.05 else "warn" if free < 0.15 else "ok"
    return {"status": status, "summary": f"{free * 100:.0f} % disk free · {agg['n']} stored files",
            "details": {"disk_total_bytes": du.total, "disk_free_bytes": du.free,
                        "stored_files": agg["n"], "stored_bytes": int(agg["b"] or 0),
                        "by_role": by_role}}


def _operations() -> dict[str, Any]:
    from apps.operations.models import Operation, OperationStatus

    now = timezone.now()
    day = Operation.objects.filter(created_at__gte=now - timedelta(days=1))
    counts = {r["status"]: r["n"] for r in day.values("status").annotate(n=Count("id"))}
    stuck = Operation.objects.filter(status__in=(OperationStatus.QUEUED, OperationStatus.RUNNING),
                                     created_at__lt=now - STUCK_AFTER).count()
    failed = counts.get(OperationStatus.FAILED, 0)
    total = sum(counts.values())
    status = "warn" if stuck or (total >= 10 and failed / total > 0.25) else "ok"
    summary = f"{total} job(s) in 24 h, {failed} failed"
    if stuck:
        summary += f"; {stuck} waiting over {int(STUCK_AFTER.total_seconds() // 60)} min"
    return {"status": status, "summary": summary,
            "details": {"last_24h": counts, "stuck": stuck}}


def _evidence() -> dict[str, Any]:
    from apps.cases.models import EvidenceItem, IntegrityStatus

    counts = {r["integrity_status"]: r["n"] for r in
              EvidenceItem.objects.values("integrity_status").annotate(n=Count("id"))}
    interval = float(getattr(settings, "UMBRA_REVERIFY_INTERVAL_SECONDS", 86400))
    stale = EvidenceItem.objects.filter(
        Q(last_verified_at__isnull=True)
        | Q(last_verified_at__lt=timezone.now() - timedelta(seconds=2 * interval + 3600))).count()
    mism = counts.get(IntegrityStatus.MISMATCH, 0)
    status = "error" if mism else "warn" if stale else "ok"
    summary = (f"{mism} item(s) fail integrity verification" if mism else
               f"{stale} item(s) not re-verified recently" if stale else
               f"{sum(counts.values())} item(s), all verified")
    return {"status": status, "summary": summary, "details": {"by_status": counts, "stale": stale}}


def _security() -> dict[str, Any]:
    from apps.accounts.models import Role, TwoFactor, User, UserSession

    now = timezone.now()
    locked = User.objects.filter(locked_until__gt=now).count()
    admins = User.objects.filter(roles__role=Role.ADMIN, is_active=True).distinct()
    with_2fa = set(TwoFactor.objects.filter(confirmed_at__isnull=False)
                   .values_list("user_id", flat=True))
    admins_no_2fa = sorted(a.username for a in admins if a.pk not in with_2fa)
    issues = []
    if settings.DEBUG:
        issues.append("DEBUG is on")
    if not settings.SESSION_COOKIE_SECURE:
        issues.append("session cookie is not Secure (plain HTTP)")
    if admins_no_2fa:
        issues.append(f"{len(admins_no_2fa)} administrator(s) without two-factor sign-in")
    if locked:
        issues.append(f"{locked} account(s) locked")
    return {"status": "warn" if issues else "ok",
            "summary": "; ".join(issues) if issues else "No security warnings",
            "details": {"locked_accounts": locked, "admins_without_2fa": admins_no_2fa,
                        "debug": settings.DEBUG, "secure_cookies": settings.SESSION_COOKIE_SECURE,
                        "active_sessions": UserSession.objects.count()}}


def _audit() -> dict[str, Any]:
    from apps.audit.models import AuditLogEntry

    head = AuditLogEntry.objects.order_by("-seq").only("seq", "entry_hash", "at").first()
    since = timezone.now() - timedelta(days=1)
    fails = AuditLogEntry.objects.filter(action="auth.login", at__gte=since,
                                         outcome__in=("FAILURE", "DENIED")).count()
    return {"status": "ok",
            "summary": f"{head.seq if head else 0} entries · {fails} failed sign-ins in 24 h",
            "details": {"entries": head.seq if head else 0,
                        "head_hash": head.entry_hash if head else None,
                        "last_entry_at": head.at if head else None,
                        "failed_signins_24h": fails}}


CHECKS: list[tuple[str, str, Callable[[], dict[str, Any]]]] = [
    ("database", "Database", _database), ("redis", "Cache and queues", _redis),
    ("workers", "Background workers", _workers), ("scheduler", "Scheduled jobs", _scheduler),
    ("storage", "Storage", _storage), ("operations", "Jobs", _operations),
    ("evidence", "Evidence integrity", _evidence), ("security", "Security posture", _security),
    ("audit", "Audit log", _audit),
]


def collect() -> dict[str, Any]:
    import django

    import umbra

    checks = [{**_check(key, fn), "label": label} for key, label, fn in CHECKS]
    states = {c["status"] for c in checks}
    overall = "error" if "error" in states else "warn" if "warn" in states else "ok"
    return {"status": overall, "checked_at": timezone.now(), "checks": checks,
            "versions": {"python": platform.python_version(), "django": django.get_version(),
                         "engine": getattr(umbra, "__version__", "unknown")}}
