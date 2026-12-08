"""Batch steganalysis: one-file-per-request upload, seal, aggregate summary, one notification."""

from __future__ import annotations

import io
import wave

import numpy as np
import pytest

from apps.notifications.models import Notification
from apps.operations.models import Operation, OperationStatus
from tests.api.test_analysis import natural_png
from tests.conftest import upload


def _wav() -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        t = np.arange(16000)
        w.writeframes((3000 * np.sin(t / 9.0)).astype("<i2").tobytes())
    return buf.getvalue()


@pytest.mark.django_db
def test_batch_runs_every_file_and_notifies_once(client_for, users, django_capture_on_commit_callbacks):
    c = client_for("investigator")
    b = c.post("/api/v1/analysis/batch", {"name": "Seized phone"}, format="json").json()
    url = f"/api/v1/analysis/batch/{b['id']}"
    assert c.post(f"{url}/start").status_code == 400  # empty batch
    with django_capture_on_commit_callbacks(execute=True):
        for i, (data, name) in enumerate([(natural_png(seed=1), "a.png"), (natural_png(seed=2), "b.png"),
                                          (_wav(), "c.wav"), (b"not media at all", "d.txt")]):
            r = c.post(f"{url}/files", {"file": upload(data, name)}, format="multipart")
            assert r.status_code == (415 if i == 3 else 202), r.content
    mid = c.get(url).json()
    assert mid["status"] == "RUNNING" and not mid["sealed"] and len(mid["items"]) == 3
    assert {i["media"] for i in mid["items"]} == {"image", "audio"}
    assert Notification.objects.count() == 0  # members never notify on their own

    done = c.post(f"{url}/start").json()
    assert done["status"] == "SUCCEEDED" and done["summary"]["total"] == 3
    assert done["summary"]["succeeded"] == 3 and done["summary"]["pending"] == 0
    assert all(i["verdict"] for i in done["items"])
    n = Notification.objects.get(user=users["investigator"])
    assert n.title == "Batch scan completed" and n.link == f"/analysis/batch/{b['id']}"
    late = c.post(f"{url}/files", {"file": upload(natural_png(seed=3))}, format="multipart")
    assert late.status_code == 409


@pytest.mark.django_db
def test_batch_completes_when_last_member_finishes(client_for, django_capture_on_commit_callbacks):
    c = client_for("operator")
    b = c.post("/api/v1/analysis/batch", {}, format="json").json()
    url = f"/api/v1/analysis/batch/{b['id']}"
    with django_capture_on_commit_callbacks(execute=False) as callbacks:
        c.post(f"{url}/files", {"file": upload(natural_png(seed=4))}, format="multipart")
    assert c.post(f"{url}/start").json()["status"] == "RUNNING"  # member still queued
    for cb in callbacks:
        cb()  # the worker runs the member; it closes the batch
    assert Operation.objects.get(pk=b["id"]).status == OperationStatus.SUCCEEDED


@pytest.mark.django_db
def test_batch_visibility(client_for):
    b = client_for("operator").post("/api/v1/analysis/batch", {}, format="json").json()
    assert client_for("investigator").get(f"/api/v1/analysis/batch/{b['id']}").status_code == 404
    assert client_for("auditor").post("/api/v1/analysis/batch", {}, format="json").status_code == 403
