"""Case tasks, discussion with @mentions, reminders and the activity timeline."""

from datetime import date, timedelta

import pytest
from django.db import DatabaseError, transaction
from rest_framework.test import APIClient

from apps.accounts.models import Role
from apps.cases.collab import remind_due_tasks
from apps.cases.models import CaseComment, CaseTask
from apps.notifications.models import Notification
from tests.api.test_phase10 import _case, _evidence
from tests.conftest import make_user


@pytest.fixture
def team(users, client_for):
    lead = client_for("investigator")
    case = _case(lead)
    analyst = make_user("analyst", Role.INVESTIGATOR)
    viewer = make_user("viewer", Role.INVESTIGATOR)
    outsider = make_user("outsider", Role.INVESTIGATOR)
    for u, r in ((analyst, "ANALYST"), (viewer, "VIEWER")):
        assert lead.post(f"/api/v1/cases/{case['id']}/members",
                         {"username": u.username, "role_in_case": r}, format="json").status_code == 201

    def client(user):
        c = APIClient()
        c.force_authenticate(user)
        return c

    return {"case": case, "lead": lead, "analyst": client(analyst), "viewer": client(viewer),
            "outsider": client(outsider), "users": {"analyst": analyst, "viewer": viewer,
                                                    "outsider": outsider, **users}}


@pytest.mark.django_db
def test_task_lifecycle_and_notifications(team):
    case, lead = team["case"], team["lead"]
    ev = _evidence(lead, case["id"])
    r = lead.post(f"/api/v1/cases/{case['id']}/tasks",
                  {"title": "Run SPA on EV", "assignee": "analyst", "priority": "HIGH",
                   "due_date": str(date.today() + timedelta(days=2)), "evidence_id": ev["id"]},
                  format="json")
    assert r.status_code == 201, r.content
    task = r.json()
    assert task["assignee"]["username"] == "analyst" and task["evidence"]["id"] == ev["id"]
    n = Notification.objects.get(user=team["users"]["analyst"], category="task")
    assert "Run SPA" in n.title and "high priority" in n.body
    # Viewers and outsiders cannot change tasks; viewers cannot be assigned.
    assert team["viewer"].patch(f"/api/v1/tasks/{task['id']}", {"status": "DONE"},
                                format="json").status_code == 403
    assert team["outsider"].patch(f"/api/v1/tasks/{task['id']}", {"status": "DONE"},
                                  format="json").status_code == 404
    assert lead.patch(f"/api/v1/tasks/{task['id']}", {"assignee": "viewer"},
                      format="json").status_code == 400
    r = team["analyst"].get("/api/v1/tasks/mine")
    assert [t["id"] for t in r.json()["results"]] == [task["id"]]
    r = team["analyst"].patch(f"/api/v1/tasks/{task['id']}", {"status": "DONE"}, format="json")
    assert r.status_code == 200 and r.json()["completed_by"]["username"] == "analyst"
    assert Notification.objects.filter(user=team["users"]["investigator"],
                                       title__startswith="Task done").exists()
    assert team["analyst"].get("/api/v1/tasks/mine").json()["results"] == []
    # Only the creator or the lead deletes.
    assert team["analyst"].delete(f"/api/v1/tasks/{task['id']}").status_code == 403
    assert lead.delete(f"/api/v1/tasks/{task['id']}").status_code == 204


@pytest.mark.django_db
def test_closed_case_blocks_tasks_and_comments(team):
    case, lead = team["case"], team["lead"]
    lead.patch(f"/api/v1/cases/{case['id']}", {"status": "CLOSED"}, format="json")
    assert lead.post(f"/api/v1/cases/{case['id']}/tasks", {"title": "x"},
                     format="json").status_code == 409
    assert lead.post(f"/api/v1/cases/{case['id']}/comments", {"body": "x"},
                     format="json").status_code == 409


@pytest.mark.django_db
def test_comments_mentions_and_append_only(team):
    case = team["case"]
    r = team["viewer"].post(f"/api/v1/cases/{case['id']}/comments",
                            {"body": "@analyst please check EV-1. cc @outsider, @viewer, @nobody"},
                            format="json")
    assert r.status_code == 201, r.content
    assert r.json()["mentions"] == ["analyst"]  # outsiders, self and unknown names are ignored
    assert Notification.objects.filter(user=team["users"]["analyst"], category="mention").count() == 1
    assert not Notification.objects.filter(user=team["users"]["outsider"]).exists()
    assert team["outsider"].post(f"/api/v1/cases/{case['id']}/comments", {"body": "hi"},
                                 format="json").status_code == 404
    r = APIClient()
    r.force_authenticate(team["users"]["auditor"])
    body = r.get(f"/api/v1/cases/{case['id']}/comments").json()
    assert len(body["results"]) == 1 and body["can_post"] is False
    assert r.post(f"/api/v1/cases/{case['id']}/comments", {"body": "x"},
                  format="json").status_code == 403
    with pytest.raises(DatabaseError), transaction.atomic():
        CaseComment.objects.filter(case_id=case["id"]).update(body="rewritten")


@pytest.mark.django_db
def test_due_reminders_are_daily_and_deduplicated(team):
    case, lead = team["case"], team["lead"]
    today = date(2026, 3, 10)
    for title, due in (("today", today), ("late", today - timedelta(days=3)),
                       ("later", today + timedelta(days=1))):
        lead.post(f"/api/v1/cases/{case['id']}/tasks",
                  {"title": title, "assignee": "analyst", "due_date": str(due)}, format="json")
    Notification.objects.all().delete()
    assert remind_due_tasks(today) == 2
    assert remind_due_tasks(today) == 0
    titles = sorted(Notification.objects.values_list("title", flat=True))
    assert titles == ["Task due today: today", "Task overdue (3 d): late"]
    CaseTask.objects.update(status="DONE")
    assert remind_due_tasks(today + timedelta(days=1)) == 0


@pytest.mark.django_db
def test_timeline_merges_records(team):
    case, lead = team["case"], team["lead"]
    ev = _evidence(lead, case["id"])
    lead.post(f"/api/v1/evidence/{ev['id']}/verify")
    lead.post(f"/api/v1/cases/{case['id']}/tasks", {"title": "Hash check"}, format="json")
    lead.post(f"/api/v1/cases/{case['id']}/comments", {"body": "Started"}, format="json")
    r = lead.get(f"/api/v1/cases/{case['id']}/timeline")
    assert r.status_code == 200
    kinds = {e["kind"] for e in r.json()["results"]}
    assert {"case", "member", "evidence", "custody", "task", "comment"} <= kinds
    ats = [e["at"] for e in r.json()["results"]]
    assert ats == sorted(ats, reverse=True)
    r = lead.get(f"/api/v1/cases/{case['id']}/timeline?kinds=comment,bogus")
    assert {e["kind"] for e in r.json()["results"]} == {"comment"}
    assert team["outsider"].get(f"/api/v1/cases/{case['id']}/timeline").status_code == 404


# ---- case export bundle ----------------------------------------------------------------------

def _zip(resp):
    import io
    import zipfile

    data = b"".join(resp.streaming_content)
    return zipfile.ZipFile(io.BytesIO(data))


@pytest.mark.django_db
def test_bundle_is_self_verifying(team):
    import hashlib

    from apps.cases.models import CustodyEvent

    case, lead = team["case"], team["lead"]
    ev = _evidence(lead, case["id"], name="photo one.png")
    lead.post(f"/api/v1/cases/{case['id']}/comments", {"body": "Bundle me"}, format="json")
    r = lead.get(f"/api/v1/cases/{case['id']}/bundle.zip?originals=1")
    assert r.status_code == 200 and r["Content-Type"] == "application/zip"
    assert r["X-Umbra-Originals"] == "1"
    z = _zip(r)
    root = case["case_number"]
    names = set(z.namelist())
    assert {f"{root}/case.json", f"{root}/evidence.csv", f"{root}/custody.json",
            f"{root}/discussion.json", f"{root}/SHA256SUMS", f"{root}/README.txt"} <= names
    original = f"{root}/originals/{ev['evidence_number']}_photo_one.png"
    assert hashlib.sha256(z.read(original)).hexdigest() == ev["registered_sha256"]
    for line in z.read(f"{root}/SHA256SUMS").decode().splitlines():
        digest, name = line.split("  ", 1)
        assert hashlib.sha256(z.read(f"{root}/{name}")).hexdigest() == digest
    assert CustodyEvent.objects.filter(evidence_item_id=ev["id"], action="DOWNLOADED",
                                       notes__contains="bundle").exists()


@pytest.mark.django_db
def test_bundle_originals_are_members_only_and_capped(team, settings):
    from rest_framework.test import APIClient

    case, lead = team["case"], team["lead"]
    _evidence(lead, case["id"])
    auditor = APIClient()
    auditor.force_authenticate(team["users"]["auditor"])
    assert auditor.get(f"/api/v1/cases/{case['id']}/bundle.zip?originals=1").status_code == 403
    r = auditor.get(f"/api/v1/cases/{case['id']}/bundle.zip")
    assert r.status_code == 200
    assert not any("/originals/" in n for n in _zip(r).namelist())
    assert team["outsider"].get(f"/api/v1/cases/{case['id']}/bundle.zip").status_code == 404
    settings.UMBRA_BUNDLE_MAX_BYTES = 10
    assert lead.get(f"/api/v1/cases/{case['id']}/bundle.zip?originals=1").status_code == 413
