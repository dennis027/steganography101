"""Phase 6: statistical steganalysis through the API (async via Celery, eager in tests)."""

import io

import numpy as np
import pytest
from PIL import Image

from apps.audit.models import AuditLogEntry
from apps.media_store.models import FileRole, StoredFile
from apps.operations.models import Operation, OperationStatus
from tests.api.test_audio_stego import wav_upload
from tests.conftest import upload


def natural_png(seed=0, size=160, lsb_rate=0.0) -> bytes:
    from scipy.ndimage import gaussian_filter

    rng = np.random.default_rng(seed)
    base = gaussian_filter(rng.normal(128, 40, (size, size, 3)), sigma=(2, 2, 0))
    base += np.linspace(-30, 30, size)[None, :, None] + rng.normal(0, 2, base.shape)
    arr = np.clip(np.round(base), 0, 255).astype(np.uint8)
    if lsb_rate:
        mask = rng.random(arr.shape) < lsb_rate
        arr[mask] = (arr[mask] & 0xFE) | rng.integers(0, 2, int(mask.sum()), dtype=np.uint8)
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, format="PNG")
    return buf.getvalue()


def _run(c, path, body, capture):
    with capture(execute=True):
        resp = c.post(path, body, format="multipart")
    assert resp.status_code == 202, resp.content
    return resp.json(), Operation.objects.get(pk=resp.json()["id"])


@pytest.mark.django_db
def test_image_analysis_clean_vs_lsb(client_for, django_capture_on_commit_callbacks):
    c = client_for("investigator")
    body, op = _run(c, "/api/v1/analysis/image", {"file": upload(natural_png())},
                    django_capture_on_commit_callbacks)
    assert body["status"] == "QUEUED" and body["kind"] == "ANALYZE_IMAGE"
    assert op.status == OperationStatus.SUCCEEDED
    clean = op.result_summary
    assert clean["verdict"] in ("NO_EVIDENCE", "WEAK")
    assert clean["limitations"] and clean["overall"]["rs"]["rate"] is not None

    _, op2 = _run(c, "/api/v1/analysis/image",
                  {"file": upload(natural_png(lsb_rate=1.0, seed=1))},
                  django_capture_on_commit_callbacks)
    s = op2.result_summary
    assert s["verdict"] in ("MODERATE", "STRONG")
    assert s["estimated_rate"] > 0.3
    # LSB-plane artefact stored, owned by the user, downloadable as PNG.
    art = StoredFile.objects.get(pk=s["artefacts"]["lsb_plane"])
    assert art.role == FileRole.ANALYSIS_ARTEFACT and art.detected_mime == "image/png"
    dl = c.get(f"/api/v1/files/{art.id}/download")
    assert dl.status_code == 200 and dl.content[:8] == b"\x89PNG\r\n\x1a\n"
    # Detail endpoint returns the finished result for polling clients.
    detail = c.get(f"/api/v1/operations/{op2.id}").json()
    assert detail["status"] == "SUCCEEDED" and detail["result_summary"]["verdict"] == s["verdict"]
    assert {f["use"] for f in detail["files"]} == {"SUSPECT", "ARTEFACT"}
    actions = list(AuditLogEntry.objects.values_list("action", flat=True))
    assert actions.count("analysis.submit") == 2 and actions.count("analysis.run") == 2


@pytest.mark.django_db
def test_umbra_signature_is_strong(client_for, django_capture_on_commit_callbacks):
    c = client_for("operator")
    emb = c.post("/api/v1/stego/image/embed", {"cover": upload(natural_png()), "text": "hi"},
                 format="multipart").json()
    stego = c.get(f"/api/v1/files/{emb['stego_file']['id']}/download").content
    _, op = _run(c, "/api/v1/analysis/image", {"file": upload(stego, "s.png")},
                 django_capture_on_commit_callbacks)
    s = op.result_summary
    assert s["verdict"] == "STRONG" and s["signature"]["algorithm"] == "image.lsb.sequential.v1"


@pytest.mark.django_db
def test_audio_analysis(client_for, django_capture_on_commit_callbacks):
    c = client_for("operator")
    _, op = _run(c, "/api/v1/analysis/audio", {"file": wav_upload()},
                 django_capture_on_commit_callbacks)
    assert op.status == OperationStatus.SUCCEEDED, op.error_code
    s = op.result_summary
    assert s["media"] == "audio" and s["verdict"] in ("NO_EVIDENCE", "WEAK", "INCONCLUSIVE")
    assert "artefacts" not in s


@pytest.mark.django_db
@pytest.mark.parametrize(("path", "body"), [
    ("/api/v1/analysis/image", lambda: {"file": wav_upload()}),
    ("/api/v1/analysis/audio", lambda: {"file": upload(natural_png())}),
])
def test_wrong_media_rejected(client_for, path, body):
    resp = client_for("operator").post(path, body(), format="multipart")
    assert resp.status_code == 415 and resp.json()["code"] == "UNSUPPORTED_MEDIA"
    assert not Operation.objects.exists()


@pytest.mark.django_db
def test_corrupt_image_fails_operation(client_for, django_capture_on_commit_callbacks):
    c = client_for("operator")
    bad = natural_png()[:200]  # PNG signature, truncated body
    _, op = _run(c, "/api/v1/analysis/image", {"file": upload(bad)},
                 django_capture_on_commit_callbacks)
    assert op.status == OperationStatus.FAILED and op.error_code
    assert op.result_summary == {}


@pytest.mark.django_db
def test_operations_are_private(client_for, django_capture_on_commit_callbacks):
    _, op = _run(client_for("operator"), "/api/v1/analysis/image",
                 {"file": upload(natural_png())}, django_capture_on_commit_callbacks)
    assert client_for("investigator").get(f"/api/v1/operations/{op.id}").status_code == 404
    art = op.result_summary["artefacts"]["lsb_plane"]
    assert client_for("investigator").get(f"/api/v1/files/{art}/download").status_code == 404


def test_task_receives_id_only():
    import inspect

    from apps.analysis.tasks import run_analysis

    assert list(inspect.signature(run_analysis.run).parameters) == ["operation_id"]
