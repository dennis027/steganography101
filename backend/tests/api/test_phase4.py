"""Phase 4: advanced algorithms through the API and the comparison endpoint."""

import base64

import pytest

from apps.audit.models import AuditLogEntry
from apps.operations.models import Operation, OperationKind
from tests.conftest import png_bytes, upload
from umbra.core.registry import list_algorithms

ALL_IDS = [a.id for a in list_algorithms("image")]


@pytest.mark.django_db
def test_algorithms_endpoint_lists_all_phase4_algorithms(client_for):
    algos = client_for("operator").get("/api/v1/algorithms").json()["algorithms"]
    available = {a["id"]: a for a in algos if a["status"] == "available"}
    assert set(ALL_IDS) <= set(available)
    assert available["image.lsb.random.v1"]["requires_password"] is True
    assert available["image.dct.qim.v1"]["domain"] == "dct"
    planned = [a for a in algos if a["status"] == "planned"]
    assert all(a["phase"] for a in planned)  # anything still planned names its phase
    assert {"video.ffv1.lsb.v1", "video.ffv1.lsb.random.v1"} <= set(available)


@pytest.mark.django_db
@pytest.mark.parametrize("algo_id", ALL_IDS)
def test_embed_extract_every_algorithm(client_for, algo_id):
    c = client_for("operator")
    resp = c.post("/api/v1/stego/image/embed",
                  {"cover": upload(png_bytes(*((256, 256) if algo_id == "image.dct.luma.qim.v1"
                                                else (96, 96)))),
                   "text": "phase four", "password": "pw",
                   "algorithm": algo_id}, format="multipart")
    assert resp.status_code == 201, resp.json()
    dl = c.get(f"/api/v1/files/{resp.json()['stego_file']['id']}/download")
    stego = b"".join(dl.streaming_content) if dl.streaming else dl.content
    out = c.post("/api/v1/stego/image/extract", {"stego": upload(stego, "s.png"), "password": "pw"},
                 format="multipart")
    assert out.status_code == 200, out.json()
    assert out.json()["text"] == "phase four" and out.json()["algorithm"] == algo_id


@pytest.mark.django_db
def test_keyed_algorithm_without_password_is_a_field_error(client_for):
    resp = client_for("operator").post(
        "/api/v1/stego/image/embed",
        {"cover": upload(png_bytes()), "text": "x", "algorithm": "image.lsb.random.v1"},
        format="multipart")
    assert resp.status_code == 400
    assert resp.json()["code"] == "VALIDATION_ERROR"
    assert "password" in resp.json()["errors"]


@pytest.mark.django_db
def test_compare_all_algorithms(client_for):
    c = client_for("operator")
    resp = c.post("/api/v1/stego/image/compare",
                  {"cover": upload(png_bytes(256, 256)), "text": "compare all of them",
                   "password": "pw"}, format="multipart")
    assert resp.status_code == 200, resp.json()
    body = resp.json()
    runs = {r["algorithm"]: r for r in body["runs"]}
    assert set(runs) == set(ALL_IDS)
    assert all(r["status"] == "ok" and r["roundtrip_verified"] for r in runs.values())
    # Detectability is measured on every verified output; marked headers are a signature.
    assert all(r["detectability"]["signature"] for r in runs.values())
    assert all(r["detectability"]["verdict"] == "STRONG" for r in runs.values())
    for algo_id, uri in body["previews"].items():
        assert algo_id in runs
        assert base64.b64decode(uri.split(",", 1)[1])[:8] == b"\x89PNG\r\n\x1a\n"
    op = Operation.objects.get(id=body["operation_id"])
    assert op.kind == OperationKind.COMPARE and op.encrypted
    assert "previews" not in op.result_summary
    assert "pw" not in str(op.params) and "password" not in str(op.result_summary)
    entry = AuditLogEntry.objects.get(action="stego.compare")
    assert entry.details["algorithms"] == ALL_IDS and entry.details["count"] == len(ALL_IDS)


@pytest.mark.django_db
def test_compare_subset_without_password(client_for):
    resp = client_for("operator").post(
        "/api/v1/stego/image/compare",
        {"cover": upload(png_bytes(64, 64)), "text": "subset",
         "algorithms": ["image.lsb.sequential.v1", "image.lsb.random.v1"]}, format="multipart")
    assert resp.status_code == 200, resp.json()
    runs = resp.json()["runs"]
    assert [r["status"] for r in runs] == ["ok", "requires_password"]
    assert list(resp.json()["previews"]) == ["image.lsb.sequential.v1"]


@pytest.mark.django_db
def test_compare_validation_and_limits(client_for, settings):
    c = client_for("operator")
    dup = c.post("/api/v1/stego/image/compare",
                 {"cover": upload(png_bytes()), "text": "x",
                  "algorithms": ["image.lsb.k2.v1", "image.lsb.k2.v1"]}, format="multipart")
    assert dup.status_code == 400
    bad = c.post("/api/v1/stego/image/compare",
                 {"cover": upload(png_bytes()), "text": "x", "algorithms": ["nope"]},
                 format="multipart")
    assert bad.status_code == 400
    settings.UMBRA_MAX_COMPARE_IMAGE_PIXELS = 1000
    big = c.post("/api/v1/stego/image/compare", {"cover": upload(png_bytes(64, 64)), "text": "x"},
                 format="multipart")
    assert big.status_code == 413 and big.json()["code"] == "LIMIT_EXCEEDED"
