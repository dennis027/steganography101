"""Phase 7: ML steganalysis through the API (async on the ml queue, eager in tests)."""

import pytest

from apps.audit.models import AuditLogEntry
from apps.operations.models import Operation, OperationStatus
from tests.api.test_analysis import natural_png
from tests.api.test_audio_stego import wav_upload
from tests.conftest import upload


def _run(c, body, capture):
    with capture(execute=True):
        resp = c.post("/api/v1/ml/classify", body, format="multipart")
    assert resp.status_code == 202, resp.content
    return resp.json(), Operation.objects.get(pk=resp.json()["id"])


@pytest.mark.django_db
def test_model_cards_list_metadata_not_weights(client_for):
    body = client_for("auditor").get("/api/v1/ml/models").json()
    card = body["models"][0]
    assert body["default"] == card["model_id"] == "umbra-steg-hgb-v1"
    assert len(card["sha256"]) == 64 and card["metrics"]["auc"] > 0.7
    assert "trees" not in card and card["limitations"]


@pytest.mark.django_db
def test_classify_returns_probability_with_context(client_for, django_capture_on_commit_callbacks):
    c = client_for("investigator")
    body, op = _run(c, {"file": upload(natural_png())}, django_capture_on_commit_callbacks)
    assert body["kind"] == "ML_CLASSIFY" and body["algorithm_id"] == "umbra-steg-hgb-v1"
    assert op.status == OperationStatus.SUCCEEDED, op.error_code
    s = op.result_summary
    assert 0 <= s["probability"] <= 1 and s["threshold"] > 0
    assert s["label"] in ("above threshold", "below threshold")
    assert set(s["contributions"]) >= {"QIM lattice", "LSB statistics"}
    assert s["model_card"]["metrics"]["false_positive_rate"] < 0.2
    assert any("synthetic" in w for w in s["warnings"])
    actions = list(AuditLogEntry.objects.values_list("action", flat=True))
    assert "ml.submit" in actions and "ml.classify" in actions


@pytest.mark.django_db
def test_tampered_model_fails_the_job(client_for, django_capture_on_commit_callbacks,
                                      monkeypatch):
    from umbra.ml import model as ml

    monkeypatch.setattr(ml, "_CACHE", {})
    monkeypatch.setitem(ml.PINNED, ml.DEFAULT_MODEL, "0" * 64)
    _, op = _run(client_for("investigator"), {"file": upload(natural_png())},
                 django_capture_on_commit_callbacks)
    assert op.status == OperationStatus.FAILED and op.error_code == "MODEL_INTEGRITY"


@pytest.mark.django_db
def test_audio_rejected_and_unknown_model_400(client_for):
    c = client_for("investigator")
    r = c.post("/api/v1/ml/classify", {"file": wav_upload()}, format="multipart")
    assert r.status_code == 415
    r = c.post("/api/v1/ml/classify", {"file": upload(natural_png()), "model": "evil"},
               format="multipart")
    assert r.status_code == 400
    assert not Operation.objects.exists()


def test_task_receives_id_only():
    import inspect

    from apps.ml_registry.tasks import run_classify

    assert list(inspect.signature(run_classify.run).parameters) == ["operation_id"]
