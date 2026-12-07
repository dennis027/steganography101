"""Phase 3.5 vertical slice: capacity → embed → download → extract via the API."""

import io

import pytest
from PIL import Image

from apps.audit.models import AuditLogEntry
from apps.media_store.models import FileRole, StoredFile
from apps.operations.models import Operation, OperationStatus
from tests.conftest import png_bytes, upload


def _content(resp) -> bytes:
    return b"".join(resp.streaming_content) if resp.streaming else resp.content


@pytest.mark.django_db
def test_algorithms_listed(client_for):
    resp = client_for("operator").get("/api/v1/algorithms")
    ids = [a["id"] for a in resp.json()["algorithms"]]
    assert "image.lsb.sequential.v1" in ids


@pytest.mark.django_db
@pytest.mark.req("FR-IMG-05")
def test_capacity(client_for):
    resp = client_for("operator").post("/api/v1/stego/image/capacity",
                                       {"cover": upload(png_bytes(40, 50)), "payload_bytes": 100},
                                       format="multipart")
    assert resp.status_code == 200, resp.json()
    cap = resp.json()["capacity"]
    assert cap["carrier_bytes"] == 40 * 50 * 3 // 8
    assert cap["fits"] is True
    assert resp.json()["image"]["width"] == 50
    text = client_for("operator").post("/api/v1/stego/image/capacity",
                                       {"cover": upload(png_bytes(40, 50)), "payload_bytes": 100,
                                        "payload_kind": "text"}, format="multipart").json()
    assert sum(cap["overhead_bytes"].values()) - sum(text["capacity"]["overhead_bytes"].values()) \
        == 3 + len("payload.bin")


@pytest.mark.django_db
def test_embed_download_extract_text_encrypted(client_for):
    c = client_for("operator")
    cover = png_bytes(96, 96)
    resp = c.post("/api/v1/stego/image/embed",
                  {"cover": upload(cover), "text": "rendezvous 0400", "password": "pw-123456",
                   "profile": "marked"}, format="multipart")
    assert resp.status_code == 201, resp.json()
    body = resp.json()
    assert body["encrypted"] is True
    assert body["quality"]["max_abs_change"] <= 1
    stego_id = body["stego_file"]["id"]

    dl = c.get(f"/api/v1/files/{stego_id}/download")
    assert dl.status_code == 200
    assert dl["Content-Disposition"].startswith("attachment;")
    assert dl["X-Content-Type-Options"] == "nosniff"
    stego_bytes = _content(dl)
    assert Image.open(io.BytesIO(stego_bytes)).format == "PNG"

    ok = c.post("/api/v1/stego/image/extract",
                {"stego": upload(stego_bytes, "s.png"), "password": "pw-123456"},
                format="multipart")
    assert ok.status_code == 200, ok.json()
    assert ok.json()["text"] == "rendezvous 0400"
    assert ok.json()["integrity_verified"] is True

    bad = c.post("/api/v1/stego/image/extract",
                 {"stego": upload(stego_bytes, "s.png"), "password": "wrong"}, format="multipart")
    assert bad.status_code == 422
    assert bad.json()["code"] == "AUTHENTICATION_FAILED"
    assert "rendezvous" not in bad.content.decode()

    missing = c.post("/api/v1/stego/image/extract", {"stego": upload(stego_bytes, "s.png")},
                     format="multipart")
    assert missing.json()["code"] == "PASSWORD_REQUIRED"


@pytest.mark.django_db
@pytest.mark.req("FR-IMG-03")
def test_original_cover_preserved_and_lineage(client_for):
    c = client_for("operator")
    cover = png_bytes(64, 64)
    body = c.post("/api/v1/stego/image/embed", {"cover": upload(cover), "text": "x"},
                  format="multipart").json()
    cover_file = StoredFile.objects.get(pk=body["cover_file"]["id"])
    stego_file = StoredFile.objects.get(pk=body["stego_file"]["id"])
    import hashlib

    assert cover_file.sha256 == hashlib.sha256(cover).hexdigest()
    assert cover_file.role == FileRole.ORIGINAL_UPLOAD
    assert stego_file.parent_id == cover_file.id


@pytest.mark.django_db
def test_file_payload_roundtrip_and_safe_download(client_for):
    c = client_for("operator")
    pdf = b"%PDF-1.4\n%fake but valid header\n%%EOF\n"
    body = c.post("/api/v1/stego/image/embed",
                  {"cover": upload(png_bytes(96, 96)), "payload_file": upload(pdf, "../../x.pdf",
                                                                               "application/pdf")},
                  format="multipart").json()
    stego = _content(c.get(f"/api/v1/files/{body['stego_file']['id']}/download"))
    out = c.post("/api/v1/stego/image/extract", {"stego": upload(stego)}, format="multipart").json()
    assert out["content_type"] == "FILE"
    assert out["file"]["filename"] == "x.pdf"
    assert out["file"]["detected_type"] == "application/pdf"
    dl = c.get(f"/api/v1/files/{out['file']['id']}/download")
    assert dl["Content-Type"] == "application/octet-stream"  # extracted payloads never inline
    assert _content(dl) == pdf


@pytest.mark.django_db
def test_stealth_profile_via_api(client_for):
    c = client_for("operator")
    body = c.post("/api/v1/stego/image/embed",
                  {"cover": upload(png_bytes(96, 96)), "text": "quiet", "password": "pw",
                   "profile": "stealth"}, format="multipart").json()
    stego = _content(c.get(f"/api/v1/files/{body['stego_file']['id']}/download"))
    nopw = c.post("/api/v1/stego/image/extract", {"stego": upload(stego)}, format="multipart")
    assert nopw.json()["code"] == "NO_PAYLOAD_FOUND"
    out = c.post("/api/v1/stego/image/extract", {"stego": upload(stego), "password": "pw"},
                 format="multipart").json()
    assert out["text"] == "quiet" and out["profile"] == "stealth"


@pytest.mark.django_db
def test_stealth_requires_password_validation(client_for):
    resp = client_for("operator").post("/api/v1/stego/image/embed",
                                       {"cover": upload(png_bytes()), "text": "x",
                                        "profile": "stealth"}, format="multipart")
    assert resp.status_code == 400


@pytest.mark.django_db
def test_capacity_exceeded_records_failed_operation(client_for):
    c = client_for("operator")
    resp = c.post("/api/v1/stego/image/embed",
                  {"cover": upload(png_bytes(16, 16)), "text": "z" * 500, "compress": False},
                  format="multipart")
    assert resp.status_code == 422
    assert resp.json()["code"] == "CAPACITY_EXCEEDED"
    op = Operation.objects.get()
    assert op.status == OperationStatus.FAILED and op.error_code == "CAPACITY_EXCEEDED"


@pytest.mark.django_db
def test_operations_listing_scoped_to_owner(client_for, users):
    op_client = client_for("operator")
    op_client.post("/api/v1/stego/image/embed", {"cover": upload(png_bytes()), "text": "a"},
                   format="multipart")
    assert len(op_client.get("/api/v1/operations").json()["results"]) == 1
    assert len(client_for("investigator").get("/api/v1/operations").json()["results"]) == 0
    assert len(client_for("auditor").get("/api/v1/operations").json()["results"]) == 1
    op_id = Operation.objects.get().id
    assert client_for("investigator").get(f"/api/v1/operations/{op_id}").status_code == 404
    detail = op_client.get(f"/api/v1/operations/{op_id}").json()
    assert {f["use"] for f in detail["files"]} == {"COVER", "STEGO"}


@pytest.mark.django_db
def test_other_users_files_not_downloadable(client_for):
    body = client_for("operator").post("/api/v1/stego/image/embed",
                                       {"cover": upload(png_bytes()), "text": "a"},
                                       format="multipart").json()
    other = client_for("investigator")
    assert other.get(f"/api/v1/files/{body['stego_file']['id']}/download").status_code == 404
    assert other.get(f"/api/v1/files/{body['stego_file']['id']}").status_code == 404


@pytest.mark.django_db
def test_embed_and_extract_are_audited(client_for):
    c = client_for("operator")
    body = c.post("/api/v1/stego/image/embed", {"cover": upload(png_bytes()), "text": "a"},
                  format="multipart").json()
    entry = AuditLogEntry.objects.get(action="stego.embed")
    assert entry.object_id == body["operation_id"]
    assert entry.details["stego_sha256"] == body["stego_file"]["sha256"]
