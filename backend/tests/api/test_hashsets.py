"""Known-hash sets: import, lookup, matching evidence, alerts and permissions."""

import hashlib

import pytest

from apps.audit.models import AuditLogEntry
from apps.hashsets.models import HashMatch, HashSet
from apps.hashsets.services import parse
from apps.notifications.models import Notification
from tests.api.test_analysis import natural_png
from tests.api.test_phase10 import _case, _evidence
from tests.conftest import upload

A = "a" * 64
B = "b" * 64


def _set(c, name="Seized tools", category="KNOWN_BAD"):
    r = c.post("/api/v1/hashsets", {"name": name, "category": category,
                                    "description": "From case CASE-2025-0042"}, format="json")
    assert r.status_code == 201, r.content
    return r.json()


def test_parse_formats():
    text = "\n".join([
        "sha256,label",
        f"{A.upper()}  invoice.exe",                # sha256sum output
        f'"{B}","stego tool v2"',                     # quoted CSV
        f"{A}",                                       # duplicate
        "# comment", "",
        "d41d8cd98f00b204e9800998ecf8427e",          # MD5: other algorithm
        "not a hash at all",
    ])
    entries, res = parse(text, 100)
    assert entries == {A: "invoice.exe", B: "stego tool v2"}
    assert (res.parsed, res.other_algorithms, res.invalid) == (3, 1, 1)
    assert res.invalid_lines == [8]


@pytest.mark.django_db
def test_import_lookup_export(client_for):
    c = client_for("investigator")
    hs = _set(c)
    r = c.post(f"/api/v1/hashsets/{hs['id']}/entries", {"text": f"{A} tool\n{B}\n{A}\nzzz"},
               format="json")
    assert r.status_code == 200, r.content
    assert r.json()["added"] == 2 and r.json()["duplicates"] == 1 and r.json()["invalid"] == 1
    r = c.post(f"/api/v1/hashsets/{hs['id']}/entries",
               {"file": upload(f"{A}\n{'c' * 64} new\n".encode(), "list.txt", "text/plain")},
               format="multipart")
    assert r.json()["added"] == 1 and r.json()["entry_count"] == 3
    r = client_for("auditor").post("/api/v1/hashsets/lookup", {"sha256": [A, "f" * 64]},
                                   format="json")
    assert r.status_code == 200 and list(r.json()["matches"]) == [A]
    assert r.json()["matches"][A][0]["label"] == "tool"
    r = c.get(f"/api/v1/hashsets/{hs['id']}/entries?q=ccc")
    assert r.json()["count"] == 1 and r.json()["results"][0]["label"] == "new"
    r = c.get(f"/api/v1/hashsets/{hs['id']}/export.csv")
    body = b"".join(r.streaming_content).decode("utf-8-sig")
    assert r.status_code == 200 and body.count("\n") == 4 and A in body
    assert AuditLogEntry.objects.filter(action="hashset.import").count() == 2


@pytest.mark.django_db
def test_registration_matches_and_alerts(client_for, users):
    c = client_for("investigator")
    data = natural_png()
    digest = hashlib.sha256(data).hexdigest()
    hs = _set(c)
    c.post(f"/api/v1/hashsets/{hs['id']}/entries", {"text": f"{digest} known stego sample"},
           format="json")
    case = _case(c)
    ev = _evidence(c, case["id"], data)
    m = HashMatch.objects.get(evidence_item_id=ev["id"])
    assert m.label == "known stego sample"
    n = Notification.objects.get(user=users["investigator"], category="hashset")
    assert n.level == "critical" and ev["evidence_number"] in n.title
    r = c.get(f"/api/v1/evidence/{ev['id']}")
    assert r.json()["hashset_matches"][0]["hashset"] == "Seized tools"
    r = c.get("/api/v1/hashsets/matches")
    assert r.json()["results"][0]["evidence_number"] == ev["evidence_number"]
    e = AuditLogEntry.objects.filter(action="hashset.match").get()
    assert e.actor_label == "umbra-system" and e.details["hashset"] == "Seized tools"


@pytest.mark.django_db
def test_import_rescans_existing_evidence_and_good_is_silent(client_for, users,
                                                            django_capture_on_commit_callbacks):
    c = client_for("investigator")
    data = natural_png()
    case = _case(c)
    ev = _evidence(c, case["id"], data)
    good = _set(c, "OS baseline", "KNOWN_GOOD")
    with django_capture_on_commit_callbacks(execute=True):
        c.post(f"/api/v1/hashsets/{good['id']}/entries",
               {"text": hashlib.sha256(data).hexdigest()}, format="json")
    assert HashMatch.objects.filter(evidence_item_id=ev["id"], hashset_id=good["id"]).exists()
    assert not Notification.objects.filter(category="hashset").exists()
    # A deactivated set is not used for lookups; reactivating rescans.
    r = c.patch(f"/api/v1/hashsets/{good['id']}", {"active": False}, format="json")
    assert r.status_code == 200 and r.json()["active"] is False
    r = c.post("/api/v1/hashsets/lookup", {"sha256": [hashlib.sha256(data).hexdigest()]},
               format="json")
    assert r.json()["matches"] == {}


@pytest.mark.django_db
def test_permissions_and_validation(client_for, users):
    from tests.conftest import make_user

    owner = client_for("investigator")
    hs = _set(owner)
    assert client_for("operator").get("/api/v1/hashsets").status_code == 403
    assert client_for("auditor").post("/api/v1/hashsets", {"name": "x", "category": "WATCH"},
                                      format="json").status_code == 403
    other = make_user("inv2", "INVESTIGATOR")
    from rest_framework.test import APIClient

    c2 = APIClient()
    c2.force_authenticate(other)
    assert c2.post(f"/api/v1/hashsets/{hs['id']}/entries", {"text": A},
                   format="json").status_code == 403
    assert c2.delete(f"/api/v1/hashsets/{hs['id']}").status_code == 403
    assert owner.post("/api/v1/hashsets", {"name": "seized TOOLS", "category": "WATCH"},
                      format="json").status_code == 400
    assert owner.post(f"/api/v1/hashsets/{hs['id']}/entries", {"text": "  "},
                      format="json").status_code == 400
    assert owner.post("/api/v1/hashsets/lookup", {"sha256": ["xyz"]},
                      format="json").status_code == 400
    owner.post(f"/api/v1/hashsets/{hs['id']}/entries", {"text": A}, format="json")
    assert owner.delete(f"/api/v1/hashsets/{hs['id']}/entries/{A}").status_code == 204
    assert HashSet.objects.get(pk=hs["id"]).entry_count == 0
    assert client_for("admin").delete(f"/api/v1/hashsets/{hs['id']}").status_code == 204


@pytest.mark.django_db
def test_import_limits(client_for, settings):
    settings.UMBRA_HASHSET_MAX_ENTRIES = 2
    c = client_for("investigator")
    hs = _set(c)
    r = c.post(f"/api/v1/hashsets/{hs['id']}/entries", {"text": f"{A}\n{B}\n{'c' * 64}"},
               format="json")
    assert r.status_code == 413 and HashSet.objects.get(pk=hs["id"]).entry_count == 0


@pytest.mark.django_db
def test_file_profile_reports_matches_to_investigators_only(client_for):
    c = client_for("investigator")
    data = b"PK\x05\x06" + bytes(18)
    hs = _set(c)
    c.post(f"/api/v1/hashsets/{hs['id']}/entries",
           {"text": f"{hashlib.sha256(data).hexdigest()} empty zip"}, format="json")
    r = c.post("/api/v1/tools/profile", {"file": upload(data, "x.zip", "application/zip")},
               format="multipart")
    assert r.json()["hashset_matches"][0]["label"] == "empty zip"
    r = client_for("operator").post("/api/v1/tools/profile",
                                    {"file": upload(data, "x.zip", "application/zip")},
                                    format="multipart")
    assert "hashset_matches" not in r.json()
