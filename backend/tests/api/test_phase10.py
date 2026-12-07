"""Phase 10: cases, evidence, chain of custody, findings and reports."""

import hashlib
import json
import re
from pathlib import Path

import pytest
from django.conf import settings
from django.db import DatabaseError, transaction

from apps.accounts.models import Role
from apps.audit.models import AuditLogEntry
from apps.cases.models import CustodyEvent, EvidenceItem, Finding
from apps.media_store.models import StoredFile
from apps.operations.models import Operation, OperationStatus
from apps.reports.models import Report, ReportStatus
from tests.api.test_analysis import natural_png
from tests.conftest import make_user, upload


@pytest.fixture
def inv2(users):
    return make_user("investigator2", Role.INVESTIGATOR)


def _case(c, title="Harbour leak"):
    resp = c.post("/api/v1/cases", {"title": title, "description": "Suspected exfiltration"},
                  format="json")
    assert resp.status_code == 201, resp.content
    return resp.json()


def _evidence(c, case_id, data=None, name="photo.png"):
    resp = c.post(f"/api/v1/cases/{case_id}/evidence",
                  {"file": upload(data or natural_png(), name),
                   "source_description": "Seized laptop, /home/user/Pictures"},
                  format="multipart")
    assert resp.status_code == 201, resp.content
    return resp.json()


def _custody(item_id):
    return list(CustodyEvent.objects.filter(evidence_item_id=item_id)
                .values_list("action", flat=True))


@pytest.mark.django_db
def test_case_numbering_membership_and_scoping(client_for, users, inv2):
    c = client_for("investigator")
    a = _case(c)
    b = _case(c, "Second")
    assert re.fullmatch(r"CASE-\d{4}-0001", a["case_number"])
    assert b["case_number"].endswith("-0002") and a["my_role"] == "LEAD"
    # Another investigator sees nothing until added; auditors and admins see everything.
    from rest_framework.test import APIClient

    other = APIClient()
    other.force_authenticate(inv2)
    assert other.get("/api/v1/cases").json()["results"] == []
    assert other.get(f"/api/v1/cases/{a['id']}").status_code == 404
    assert len(client_for("auditor").get("/api/v1/cases").json()["results"]) == 2
    assert client_for("admin").get(f"/api/v1/cases/{a['id']}").status_code == 200
    assert AuditLogEntry.objects.filter(action="case.create").count() == 2


@pytest.mark.django_db
def test_members_roles_and_last_lead(client_for, users, inv2):
    from rest_framework.test import APIClient

    c = client_for("investigator")
    case = _case(c)
    url = f"/api/v1/cases/{case['id']}/members"
    cands = c.get(url).json()["candidates"]
    assert [x["username"] for x in cands] == ["investigator2"]
    bad = c.post(url, {"username": "operator", "role_in_case": "ANALYST"}, format="json")
    assert bad.status_code == 400 and "username" in bad.json()["errors"]
    assert c.post(url, {"username": "investigator2", "role_in_case": "VIEWER"},
                  format="json").status_code == 201
    viewer = APIClient()
    viewer.force_authenticate(inv2)
    assert viewer.get(f"/api/v1/cases/{case['id']}").status_code == 200
    denied = viewer.post(f"/api/v1/cases/{case['id']}/evidence",
                         {"file": upload(natural_png()), "source_description": "x"},
                         format="multipart")
    assert denied.status_code == 403
    assert viewer.post(url, {"username": "investigator2", "role_in_case": "LEAD"},
                       format="json").status_code == 403
    assert c.delete(f"{url}/investigator").status_code == 409  # last lead stays
    assert c.delete(f"{url}/investigator2").status_code == 204


@pytest.mark.django_db
def test_evidence_registration_custody_download_verify(client_for):
    c = client_for("investigator")
    case = _case(c)
    data = natural_png(seed=3)
    ev = _evidence(c, case["id"], data)
    assert re.fullmatch(r"EV-\d{4}-000001", ev["evidence_number"])
    assert ev["registered_sha256"] == hashlib.sha256(data).hexdigest()
    assert ev["integrity_status"] == "VERIFIED" and ev["file"]["filename"] == "photo.png"
    dl = c.get(f"/api/v1/evidence/{ev['id']}/download")
    assert dl.status_code == 200
    assert b"".join(dl.streaming_content) if dl.streaming else dl.content == data
    # Auditors verify integrity but do not take copies of evidence.
    aud = client_for("auditor")
    assert aud.get(f"/api/v1/evidence/{ev['id']}/download").status_code == 403
    assert aud.post(f"/api/v1/evidence/{ev['id']}/verify").json()["integrity_status"] == "VERIFIED"
    assert _custody(ev["id"]) == ["REGISTERED", "DOWNLOADED", "VERIFIED"]
    custody = c.get(f"/api/v1/evidence/{ev['id']}/custody").json()["results"]
    assert {e["sha256_at_event"] for e in custody} == {ev["registered_sha256"]}
    assert all(e["actor"]["username"] for e in custody)


@pytest.mark.django_db
def test_tampered_evidence_is_detected_and_never_served(client_for):
    c = client_for("investigator")
    case = _case(c)
    ev = _evidence(c, case["id"], natural_png(seed=101))
    blob = next(p for p in Path(settings.UMBRA_STORE_ROOT).rglob(ev["registered_sha256"]))
    blob.chmod(0o644)
    blob.write_bytes(blob.read_bytes()[:-1] + b"\x00")
    out = c.post(f"/api/v1/evidence/{ev['id']}/verify").json()
    assert out["integrity_status"] == "MISMATCH"
    assert c.get(f"/api/v1/evidence/{ev['id']}/download").status_code == 409
    assert c.post(f"/api/v1/evidence/{ev['id']}/analyze", {"method": "statistical"},
                  format="json").status_code == 409
    entry = AuditLogEntry.objects.filter(action="evidence.verify").last()
    assert entry.outcome == "FAILURE" and entry.details["integrity"] == "MISMATCH"
    # Registering the authentic bytes again repairs the store; history keeps the mismatch.
    again = _evidence(c, case["id"], natural_png(seed=101))
    assert c.post(f"/api/v1/evidence/{again['id']}/verify").json()["integrity_status"] == "VERIFIED"
    assert c.post(f"/api/v1/evidence/{ev['id']}/verify").json()["integrity_status"] == "VERIFIED"
    notes = list(CustodyEvent.objects.filter(evidence_item_id=ev["id"], action="VERIFIED")
                 .values_list("notes", flat=True))
    assert "does NOT match" in notes[0] and "matches" in notes[-1]


@pytest.mark.django_db
def test_custody_is_append_only_in_the_database(client_for):
    c = client_for("investigator")
    ev = _evidence(c, _case(c)["id"])
    with pytest.raises(DatabaseError), transaction.atomic():
        CustodyEvent.objects.filter(evidence_item_id=ev["id"]).update(notes="rewritten")
    with pytest.raises(DatabaseError), transaction.atomic():
        CustodyEvent.objects.filter(evidence_item_id=ev["id"]).delete()


@pytest.mark.django_db
def test_analyse_evidence_in_place(client_for, django_capture_on_commit_callbacks):
    c = client_for("investigator")
    ev = _evidence(c, _case(c)["id"])
    files_before = StoredFile.objects.filter(role="ORIGINAL_UPLOAD").count()
    with django_capture_on_commit_callbacks(execute=True):
        stat = c.post(f"/api/v1/evidence/{ev['id']}/analyze", {"method": "statistical"},
                      format="json")
        ml = c.post(f"/api/v1/evidence/{ev['id']}/analyze", {"method": "ml"}, format="json")
    assert stat.status_code == ml.status_code == 202
    ops = Operation.objects.filter(evidence_item_id=ev["id"])
    assert {o.kind for o in ops} == {"ANALYZE_IMAGE", "ML_CLASSIFY"}
    assert all(o.status == OperationStatus.SUCCEEDED for o in ops)
    # The registered original was analysed; no copy was stored.
    assert StoredFile.objects.filter(role="ORIGINAL_UPLOAD").count() == files_before
    assert all(o.result_summary["file"]["sha256"] == ev["registered_sha256"] for o in ops)
    assert _custody(ev["id"]).count("ANALYSED") == 2
    detail = c.get(f"/api/v1/evidence/{ev['id']}").json()
    assert {o["kind"] for o in detail["operations"]} == {"ANALYZE_IMAGE", "ML_CLASSIFY"}
    assert any("verdict" in o for o in detail["operations"])
    listed = c.get(f"/api/v1/cases/{detail['case_id']}/operations").json()["results"]
    assert {o["evidence_number"] for o in listed} == {ev["evidence_number"]} and len(listed) == 2


@pytest.mark.django_db
def test_findings_are_typed_cited_and_corrected_not_edited(client_for, users,
                                                           django_capture_on_commit_callbacks):
    c = client_for("investigator")
    case = _case(c)
    other_case = _case(c, "Unrelated")
    ev = _evidence(c, case["id"])
    other_ev = _evidence(c, other_case["id"])
    with django_capture_on_commit_callbacks(execute=True):
        op_id = c.post(f"/api/v1/evidence/{ev['id']}/analyze", {"method": "statistical"},
                       format="json").json()["id"]
        foreign = c.post(f"/api/v1/evidence/{other_ev['id']}/analyze",
                         {"method": "statistical"}, format="json").json()["id"]
    url = f"/api/v1/cases/{case['id']}/findings"
    assert c.post(url, {"kind": "AUTOMATED_RESULT", "text": "x"},
                  format="json").status_code == 400
    cross = c.post(url, {"kind": "AUTOMATED_RESULT", "text": "x", "operation_id": foreign},
                   format="json")
    assert cross.status_code == 400 and "operation_id" in cross.json()["errors"]
    auto = c.post(url, {"kind": "AUTOMATED_RESULT", "text": "No LSB evidence",
                        "operation_id": op_id}, format="json").json()
    assert auto["evidence_number"] == ev["evidence_number"]
    first = c.post(url, {"kind": "ANALYST_INTERPRETATION", "text": "Probably clean"},
                   format="json").json()
    fix = c.post(url, {"kind": "ANALYST_INTERPRETATION", "text": "Inconclusive at low rates",
                       "supersedes": first["id"]}, format="json")
    assert fix.status_code == 201
    assert Finding.objects.get(pk=first["id"]).superseded_by_id is not None
    again = c.post(url, {"kind": "OBSERVED_FACT", "text": "x", "supersedes": first["id"]},
                   format="json")
    assert again.status_code == 400
    rows = {f["id"]: f for f in c.get(url).json()["results"]}
    assert rows[first["id"]]["superseded_by_id"] == fix.json()["id"]
    assert rows[fix.json()["id"]]["supersedes_id"] == first["id"]


@pytest.mark.django_db
def test_closed_case_is_read_only_until_reopened(client_for):
    c = client_for("investigator")
    case = _case(c)
    assert c.patch(f"/api/v1/cases/{case['id']}", {"status": "CLOSED"},
                   format="json").json()["closed_at"]
    resp = c.post(f"/api/v1/cases/{case['id']}/evidence",
                  {"file": upload(natural_png()), "source_description": "x"},
                  format="multipart")
    assert resp.status_code == 409 and resp.json()["code"] == "CASE_CLOSED"
    c.patch(f"/api/v1/cases/{case['id']}", {"status": "OPEN"}, format="json")
    _evidence(c, case["id"])


@pytest.mark.django_db
def test_report_pdf_and_json(client_for, django_capture_on_commit_callbacks):
    c = client_for("investigator")
    case = _case(c)
    ev = _evidence(c, case["id"])
    with django_capture_on_commit_callbacks(execute=True):
        op_id = c.post(f"/api/v1/evidence/{ev['id']}/analyze", {"method": "statistical"},
                       format="json").json()["id"]
    c.post(f"/api/v1/cases/{case['id']}/findings",
           {"kind": "AUTOMATED_RESULT", "text": "Detector suite run", "operation_id": op_id},
           format="json")
    with django_capture_on_commit_callbacks(execute=True):
        resp = c.post(f"/api/v1/cases/{case['id']}/reports",
                      {"analyst_conclusion": "No hidden content was demonstrated."}, format="json")
    assert resp.status_code == 202, resp.content
    rep = Report.objects.get(pk=resp.json()["id"])
    assert rep.status == ReportStatus.READY and re.fullmatch(r"RPT-\d{4}-0001", rep.report_number)

    def get(fmt):
        r = c.get(f"/api/v1/reports/{rep.id}/download?format={fmt}")
        assert r.status_code == 200
        return b"".join(r.streaming_content) if r.streaming else r.content

    raw = get("json")
    assert hashlib.sha256(raw).hexdigest() == rep.sha256_json
    doc = json.loads(raw)
    assert doc["format"] == "umbra.case-report" and doc["case"]["case_number"] == case["case_number"]
    e = doc["evidence"][0]
    assert e["registered_sha256"] == e["sha256_at_report"] == ev["registered_sha256"]
    assert [x["action"] for x in e["custody"]] == ["REGISTERED", "ANALYSED"]
    assert doc["analyses"][0]["statistical"]["verdict"]
    assert doc["findings"]["current"][0]["operation_id"] == op_id
    assert doc["audit"]["chain_valid"] and doc["audit"]["head_hash"] == rep.audit_head_hash
    assert "password" not in raw.decode().lower()
    pdf = get("pdf")
    assert pdf[:5] == b"%PDF-" and hashlib.sha256(pdf).hexdigest() == rep.sha256_pdf
    # Inclusion is itself a custody event, and the report record is audited.
    assert _custody(ev["id"])[-1] == "EXPORTED_IN_REPORT"
    actions = set(AuditLogEntry.objects.values_list("action", flat=True))
    assert {"report.submit", "report.generate", "report.download"} <= actions
    assert client_for("auditor").get(f"/api/v1/reports/{rep.id}").status_code == 200
    assert client_for("operator").get(f"/api/v1/reports/{rep.id}").status_code == 403


@pytest.mark.django_db
def test_report_flags_tampered_evidence(client_for, django_capture_on_commit_callbacks):
    c = client_for("investigator")
    case = _case(c)
    ev = _evidence(c, case["id"], natural_png(seed=102))
    blob = next(p for p in Path(settings.UMBRA_STORE_ROOT).rglob(ev["registered_sha256"]))
    blob.chmod(0o644)
    blob.write_bytes(b"tampered")
    with django_capture_on_commit_callbacks(execute=True):
        rid = c.post(f"/api/v1/cases/{case['id']}/reports", {}, format="json").json()["id"]
    rep = Report.objects.get(pk=rid)
    assert rep.status == ReportStatus.READY
    assert rep.operation.result_summary["integrity_mismatches"] == 1
    assert EvidenceItem.objects.get(pk=ev["id"]).integrity_status == "MISMATCH"
    ev_custody = CustodyEvent.objects.filter(evidence_item_id=ev["id"]).last()
    assert ev_custody.sha256_at_event == hashlib.sha256(b"tampered").hexdigest()


def test_report_timestamp_filter():
    from apps.reports.templatetags.report_tags import ts

    assert ts("2026-12-07T20:05:42.623718+00:00") == "2026-12-07 20:05:42 UTC"
    assert ts("2026-12-07T22:05:42+02:00") == "2026-12-07 20:05:42 UTC"
    assert ts(None) == "" and ts("not a date") == "not a date"


@pytest.mark.django_db
def test_analysis_refuses_unsupported_evidence_media(client_for):
    from tests.api.test_audio_stego import wav_upload

    c = client_for("investigator")
    case = _case(c)
    doc = c.post(f"/api/v1/cases/{case['id']}/evidence",
                 {"file": upload(b"%PDF-1.4\n%%EOF\n", "memo.pdf", "application/pdf"),
                  "source_description": "Email attachment"}, format="multipart").json()
    resp = c.post(f"/api/v1/evidence/{doc['id']}/analyze", {"method": "statistical"}, format="json")
    assert resp.status_code == 415 and "document" in resp.json()["detail"]
    wav = c.post(f"/api/v1/cases/{case['id']}/evidence",
                 {"file": wav_upload(), "source_description": "Voicemail"}, format="multipart").json()
    assert c.post(f"/api/v1/evidence/{wav['id']}/analyze", {"method": "ml"},
                  format="json").status_code == 415
