"""Notification centre and scheduled evidence re-verification."""

from __future__ import annotations

from pathlib import Path

import pytest
from django.conf import settings
from django.core.management import call_command

from apps.accounts.system import SYSTEM_USERNAME
from apps.audit.models import AuditLogEntry
from apps.cases.integrity import reverify_all
from apps.cases.models import CustodyEvent, EvidenceItem
from apps.notifications.models import Notification
from apps.notifications.services import notify
from tests.api.test_phase10 import _case, _evidence, inv2, natural_png  # noqa: F401
from tests.conftest import upload


@pytest.mark.django_db
def test_inbox_is_per_user_and_marks_read(client_for, users):
    notify(users["operator"], "Hello", dedupe_key="k1")
    assert notify(users["operator"], "Hello again", dedupe_key="k1") is None  # de-duplicated
    notify(users["investigator"], "Not yours")
    c = client_for("operator")
    body = c.get("/api/v1/notifications").json()
    assert body["unread"] == 1 and [n["title"] for n in body["results"]] == ["Hello"]
    nid = body["results"][0]["id"]
    other = Notification.objects.get(user=users["investigator"])
    assert c.post(f"/api/v1/notifications/{other.id}/read").status_code == 404
    assert c.post(f"/api/v1/notifications/{nid}/read").json()["read_at"]
    assert c.get("/api/v1/notifications").json()["unread"] == 0
    notify(users["operator"], "Two")
    notify(users["operator"], "Three")
    assert c.post("/api/v1/notifications/read-all").json()["marked"] == 2
    assert client_for(None).get("/api/v1/notifications").status_code in (401, 403)


@pytest.mark.django_db
def test_background_job_notifies_owner_once(client_for, users, django_capture_on_commit_callbacks):
    c = client_for("investigator")
    with django_capture_on_commit_callbacks(execute=True):
        resp = c.post("/api/v1/analysis/image", {"file": upload(natural_png(seed=3), "a.png")},
                      format="multipart")
    assert resp.status_code == 202, resp.content
    items = c.get("/api/v1/notifications").json()["results"]
    assert len(items) == 1
    n = items[0]
    assert n["title"] == "Image analysis completed" and n["link"].endswith(resp.json()["id"])
    from apps.notifications.services import operation_finished

    operation_finished(resp.json()["id"])  # a retry does not notify twice
    assert Notification.objects.filter(user=users["investigator"]).count() == 1


@pytest.mark.django_db
def test_member_added_is_notified(client_for, users, inv2):  # noqa: F811
    c = client_for("investigator")
    case = _case(c)
    c.post(f"/api/v1/cases/{case['id']}/members", {"username": "investigator2", "role_in_case": "ANALYST"},
           format="json")
    n = Notification.objects.get(user=inv2)
    assert n.title == f"Added to case {case['case_number']}" and n.link == f"/cases/{case['id']}"


@pytest.mark.django_db
def test_scheduled_reverify_detects_tampering_and_alerts(client_for, users):
    c = client_for("investigator")
    case = _case(c)
    good = _evidence(c, case["id"], natural_png(seed=201))
    bad = _evidence(c, case["id"], natural_png(seed=202))

    run = reverify_all()
    assert run.checked == 2 and run.verified == 2 and not run.mismatched
    # Routine passes do not add custody events.
    assert CustodyEvent.objects.filter(action="VERIFIED").count() == 0

    blob = next(p for p in Path(settings.UMBRA_STORE_ROOT).rglob(bad["registered_sha256"]))
    blob.chmod(0o644)
    blob.write_bytes(blob.read_bytes()[:-1] + b"\x00")
    run = reverify_all()
    assert run.mismatched == [bad["evidence_number"]]
    assert EvidenceItem.objects.get(pk=bad["id"]).integrity_status == "MISMATCH"
    assert EvidenceItem.objects.get(pk=good["id"]).integrity_status == "VERIFIED"
    ev = CustodyEvent.objects.get(evidence_item_id=bad["id"], action="VERIFIED")
    assert ev.actor.username == SYSTEM_USERNAME and "does NOT match" in ev.notes
    entry = AuditLogEntry.objects.filter(action="evidence.reverify").order_by("seq").last()
    assert entry.outcome == "FAILURE" and entry.details["mismatched"] == [bad["evidence_number"]]
    # Case lead and administrator are alerted, once per distinct mismatch.
    for who in ("investigator", "admin"):
        alerts = Notification.objects.filter(user=users[who], category="integrity")
        assert alerts.count() == 1 and alerts[0].level == "critical"
    reverify_all()
    assert Notification.objects.filter(category="integrity").count() == 2
    assert Notification.objects.filter(user=users["operator"]).count() == 0

    call_command("verify_evidence")  # the management command uses the same code path


@pytest.mark.django_db
def test_system_account_is_hidden_and_reserved(client_for):
    reverify_all()
    admin = client_for("admin")
    names = [u["username"] for u in admin.get("/api/v1/admin/users").json()["results"]]
    assert SYSTEM_USERNAME not in names
    resp = admin.post("/api/v1/admin/users", {"username": SYSTEM_USERNAME.upper(), "full_name": "x",
                                               "email": "", "roles": ["ADMIN"],
                                               "password": "Valid-Password-123!"}, format="json")
    assert resp.status_code == 400
