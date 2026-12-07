"""Phase 8: error correction through the API and the robustness matrix job."""

import io

import pytest
from PIL import Image

from apps.operations.models import Operation, OperationKind, OperationStatus
from tests.api.test_analysis import natural_png
from tests.conftest import upload


def jpeg_of(png: bytes, quality: int = 75) -> bytes:
    buf = io.BytesIO()
    Image.open(io.BytesIO(png)).convert("RGB").save(buf, format="PNG")
    im = Image.open(buf)
    out = io.BytesIO()
    im.save(out, format="JPEG", quality=quality)
    # Re-encode to PNG so the API's lossless-cover rules are not what is being tested.
    dec = io.BytesIO()
    Image.open(io.BytesIO(out.getvalue())).save(dec, format="PNG")
    return dec.getvalue()


@pytest.mark.django_db
def test_capacity_reports_ecc_overhead(client_for):
    c = client_for("operator")
    body = {"cover": upload(natural_png(size=256)), "algorithm": "image.dwt.haar.qim.v1"}
    plain = c.post("/api/v1/stego/image/capacity", body, format="multipart").json()["capacity"]
    body = {"cover": upload(natural_png(size=256)), "algorithm": "image.dwt.haar.qim.v1",
            "ecc": "high"}
    high = c.post("/api/v1/stego/image/capacity", body, format="multipart").json()["capacity"]
    assert high["ecc_nsym"] == 64 and high["overhead_bytes"]["ecc"] > 0
    assert high["overhead_bytes"]["container"] == 240
    assert high["usable_bytes"] < plain["usable_bytes"]


@pytest.mark.django_db
def test_luma_qim_with_ecc_survives_jpeg(client_for):
    c = client_for("operator")
    emb = c.post("/api/v1/stego/image/embed", {
        "cover": upload(natural_png(size=512)), "algorithm": "image.dct.luma.qim.v1",
        "text": "survives recompression", "ecc": "medium"}, format="multipart")
    assert emb.status_code == 201, emb.content
    e = emb.json()
    assert e["ecc_nsym"] == 32 and e["ecc"] == "medium"
    stego = c.get(f"/api/v1/files/{e['stego_file']['id']}/download").content
    ext = c.post("/api/v1/stego/image/extract", {"stego": upload(jpeg_of(stego, 75), "j.png")},
                 format="multipart")
    assert ext.status_code == 200, ext.content
    x = ext.json()
    assert x["text"] == "survives recompression" and x["container_version"] == 2
    assert x["integrity_verified"] is True


@pytest.mark.django_db
@pytest.mark.parametrize("body", [
    {"algorithm": "image.lsb.random.v1", "password": "a-password-1", "ecc": "low"},
    {"profile": "stealth", "password": "a-password-1", "ecc": "low"},
    {"ecc": "ultra"},
])
def test_ecc_rejected_where_unsupported(client_for, body):
    r = client_for("operator").post("/api/v1/stego/image/embed", {
        "cover": upload(natural_png()), "text": "x", **body}, format="multipart")
    assert r.status_code == 400
    assert not Operation.objects.exists()


@pytest.mark.django_db
def test_planned_list_no_longer_has_ecc(client_for):
    algos = client_for("operator").get("/api/v1/algorithms").json()["algorithms"]
    ids = {a["id"] for a in algos}
    assert "image.ecc.rs.v2" not in ids and "image.dct.luma.qim.v1" in ids


@pytest.mark.django_db
def test_robustness_job(client_for, django_capture_on_commit_callbacks):
    c = client_for("operator")
    opts = c.get("/api/v1/stego/robustness/options").json()
    assert {"jpeg75", "none", "crop"} <= {a["id"] for a in opts["attacks"]}
    with django_capture_on_commit_callbacks(execute=True):
        r = c.post("/api/v1/stego/image/robustness", {
            "cover": upload(natural_png(size=256)), "payload_bytes": 32,
            "algorithms": ["image.lsb.sequential.v1", "image.dct.luma.qim.v1"],
            "ecc_levels": ["none", "high"], "attacks": ["none", "jpeg75"]}, format="multipart")
    assert r.status_code == 202, r.content
    op = Operation.objects.get(pk=r.json()["id"])
    assert op.kind == OperationKind.ROBUSTNESS_TEST and op.status == OperationStatus.SUCCEEDED
    rows = {(x["algorithm"], x["ecc"]): x for x in op.result_summary["rows"]}
    assert len(rows) == 4
    lsb = {c["attack"]: c for c in rows[("image.lsb.sequential.v1", "none")]["cells"]}
    assert lsb["none"]["recovered"] and not lsb["jpeg75"]["recovered"]
    luma = {c["attack"]: c for c in rows[("image.dct.luma.qim.v1", "none")]["cells"]}
    assert luma["jpeg75"]["recovered"]
    assert "password" not in str(op.params).lower()


@pytest.mark.django_db
@pytest.mark.parametrize("body", [
    {"attacks": ["gamma-ray"]},
    {"algorithms": ["audio.wav.lsb.v1"]},
    {"payload_bytes": 5},
])
def test_robustness_validation(client_for, body):
    r = client_for("operator").post("/api/v1/stego/image/robustness", {
        "cover": upload(natural_png()), **body}, format="multipart")
    assert r.status_code == 400


def test_task_receives_id_only():
    import inspect

    from apps.operations.tasks import run_robustness

    assert list(inspect.signature(run_robustness.run).parameters) == ["operation_id"]
