"""CSV exports (scoped, audited, injection-safe) and global search (never wider than lists)."""

from __future__ import annotations

import csv
import io

import pytest

from apps.audit.models import AuditLogEntry
from apps.common.csv_export import safe_cell
from apps.operations.models import Operation, OperationKind, OperationStatus
from tests.api.test_phase10 import _case, _evidence, inv2, natural_png  # noqa: F401


def _csv(resp) -> list[list[str]]:
    assert resp.status_code == 200, resp.content
    assert resp["Content-Type"].startswith("text/csv")
    body = b"".join(resp.streaming_content).decode("utf-8-sig")
    return list(csv.reader(io.StringIO(body)))


def _op(user, kind=OperationKind.EMBED, **kw):
    return Operation.objects.create(user=user, kind=kind, status=OperationStatus.SUCCEEDED,
                                    algorithm_id="lsb.v1", **kw)


def test_safe_cell_neutralises_formulas():
    assert safe_cell("=HYPERLINK(\"x\")") == "'=HYPERLINK(\"x\")"
    for s in ("+1", "-1", "@SUM(A1)", "\tx", "\rx"):
        assert safe_cell(s).startswith("'")
    assert safe_cell("photo.png") == "photo.png" and safe_cell(None) == ""


@pytest.mark.django_db
def test_operations_export_is_scoped_filtered_and_audited(client_for, users):
    _op(users["operator"], result_summary={"payload_sha256": "ab" * 32, "payload_bytes": 5})
    _op(users["operator"], kind=OperationKind.EXTRACT)
    _op(users["investigator"])
    rows = _csv(client_for("operator").get("/api/v1/operations/export.csv"))
    assert rows[0][:4] == ["created_at", "id", "kind", "status"]
    assert len(rows) == 3 and {r[6] for r in rows[1:]} == {"operator"}
    rows = _csv(client_for("operator").get("/api/v1/operations/export.csv?kind=EXTRACT"))
    assert len(rows) == 2 and rows[1][2] == "EXTRACT"
    assert len(_csv(client_for("admin").get("/api/v1/operations/export.csv"))) == 4
    e = AuditLogEntry.objects.filter(action="export.csv").order_by("seq").first()
    assert e.details == {"kind": "operations", "count": 2}


@pytest.mark.django_db
def test_audit_export_is_for_auditors_and_carries_chain_hashes(client_for):
    assert client_for("operator").get("/api/v1/audit/export.csv").status_code == 403
    client_for("investigator").get("/api/v1/operations/export.csv")
    rows = _csv(client_for("auditor").get("/api/v1/audit/export.csv?action=export"))
    # The export is audited before it streams, so it lists itself: header + 2 entries.
    assert rows[0][-2:] == ["prev_hash", "entry_hash"] and len(rows) == 3
    assert rows[-1][2] == "auditor" and rows[-1][5] == "audit"
    assert all(len(r[-1]) == 64 for r in rows[1:])


@pytest.mark.django_db
def test_evidence_register_export_escapes_user_text(client_for, users, inv2):  # noqa: F811
    c = client_for("investigator")
    case = _case(c)
    _evidence(c, case["id"], natural_png(seed=301), name="=cmd.png")
    resp = c.get(f"/api/v1/cases/{case['id']}/evidence.csv")
    rows = _csv(resp)
    assert rows[1][1] == "'=cmd.png" and len(rows[1][2]) == 64
    assert resp["X-Umbra-Rows"] == "1" and resp["X-Umbra-Truncated"] == "false"
    other = client_for(None)
    other.force_authenticate(inv2)
    assert other.get(f"/api/v1/cases/{case['id']}/evidence.csv").status_code == 404


@pytest.mark.django_db
def test_search_respects_visibility(client_for, users, inv2):  # noqa: F811
    c = client_for("investigator")
    case = _case(c, title="Harbour leak")
    ev = _evidence(c, case["id"], natural_png(seed=302), name="dock-camera.png")
    op = _op(users["operator"], result_summary={"payload_sha256": "cd" * 32})

    hits = c.get("/api/v1/search?q=harbour").json()["results"]
    assert [h["type"] for h in hits] == ["case"] and hits[0]["link"] == f"/cases/{case['id']}"
    hits = c.get(f"/api/v1/search?q={ev['registered_sha256'][:12]}").json()["results"]
    assert hits[0]["type"] == "evidence" and hits[0]["link"] == f"/evidence/{ev['id']}"
    assert c.get("/api/v1/search?q=dock-camera").json()["results"][0]["type"] == "evidence"

    # Not a member: the same queries return nothing.
    other = client_for(None)
    other.force_authenticate(inv2)
    assert other.get("/api/v1/search?q=harbour").json()["results"] == []
    assert other.get(f"/api/v1/search?q={ev['registered_sha256'][:12]}").json()["results"] == []

    # Operations: the owner finds theirs by id prefix or payload hash; others do not.
    oc = client_for("operator")
    assert oc.get(f"/api/v1/search?q={str(op.id)[:8]}").json()["results"][0]["id"] == str(op.id)
    assert oc.get("/api/v1/search?q=" + "cd" * 6).json()["results"][0]["id"] == str(op.id)
    assert c.get("/api/v1/search?q=" + "cd" * 6).json()["results"] == []
    assert oc.get("/api/v1/search?q=harbour").json()["results"] == []  # operators see no cases
    assert oc.get("/api/v1/search?q=a").json()["results"] == []
    assert client_for(None).get("/api/v1/search?q=harbour").status_code in (401, 403)
