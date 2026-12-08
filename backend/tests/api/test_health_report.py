"""Administrator health report and scheduled-job heartbeats."""

from datetime import timedelta
from unittest import mock

import pytest
from django.core.cache import cache
from django.utils import timezone

from apps.common import health, heartbeat


@pytest.fixture(autouse=True)
def _no_external(monkeypatch):
    """Redis and Celery are not available to unit tests: stub them with measurable fakes."""
    class FakeRedis:
        def info(self, section):
            return {"used_memory": 1024} if section == "memory" else {"connected_clients": 3}

        def llen(self, q):
            return 60 if q == "analysis" else 0

    monkeypatch.setattr("redis.Redis.from_url", lambda *a, **k: FakeRedis())
    from config.celery import app

    monkeypatch.setattr(app.control, "ping", lambda timeout: [{"celery@w1": {"ok": "pong"}}])
    cache.clear()


@pytest.mark.django_db
def test_report_shape_and_permissions(client_for):
    r = client_for("admin").get("/api/v1/admin/health")
    assert r.status_code == 200, r.content
    body = r.json()
    by = {c["name"]: c for c in body["checks"]}
    assert set(by) == {"database", "redis", "workers", "scheduler", "storage", "operations",
                       "evidence", "security", "audit"}
    assert by["database"]["status"] == "ok" and by["workers"]["details"]["workers"] == ["celery@w1"]
    assert by["redis"]["status"] == "warn" and "analysis" in by["redis"]["summary"]
    assert by["scheduler"]["status"] == "warn"  # nothing has run in a fresh test database
    assert body["status"] in ("warn", "error") and body["versions"]["python"]
    for role in ("operator", "investigator", "auditor"):
        assert client_for(role).get("/api/v1/admin/health").status_code == 403


@pytest.mark.django_db
def test_scheduler_states_follow_heartbeats(settings):
    settings.CELERY_BEAT_SCHEDULE = {"a": {"task": "job.a", "schedule": 60.0},
                                     "b": {"task": "job.b", "schedule": 60.0},
                                     "c": {"task": "job.c", "schedule": 60.0}}
    heartbeat.beat("job.a")
    heartbeat.beat("job.b", ok=False)
    old = (timezone.now() - timedelta(hours=1)).isoformat()
    cache.set("heartbeat:job.c", {"at": old, "ok": True}, 60)
    jobs = {j["task"]: j for j in health._scheduler()["details"]["jobs"]}
    assert (jobs["job.a"]["status"], jobs["job.b"]["note"], jobs["job.c"]["note"]) == \
        ("ok", "last run failed", "overdue")


def test_heartbeat_decorator_records_failure():
    cache.clear()

    @heartbeat.records("job.x")
    def boom():
        raise RuntimeError("x")

    with pytest.raises(RuntimeError):
        boom()
    assert heartbeat.last("job.x")["ok"] is False


@pytest.mark.django_db
def test_failed_check_is_reported_not_raised(client_for):
    from config.celery import app

    with mock.patch.object(app.control, "ping", side_effect=OSError("down")):
        checks = {c["name"]: c for c in health.collect()["checks"]}
    assert checks["workers"]["status"] == "error" and "OSError" in checks["workers"]["summary"]


@pytest.mark.django_db
def test_security_flags_admin_without_2fa(users):
    s = health._security()
    assert "admin" in s["details"]["admins_without_2fa"] and s["status"] == "warn"
