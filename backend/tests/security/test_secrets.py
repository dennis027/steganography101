"""Passwords must never be persisted or logged (NFR-SEC-02, threat #6)."""

import json
import logging

import pytest
from django.core.exceptions import ValidationError

from apps.audit.models import AuditLogEntry
from apps.common.logging import JsonFormatter, SecretScrubFilter, scrub
from apps.operations.models import Operation
from tests.conftest import png_bytes, upload

SECRET = "Sup3r-Secret-Canary-Passphrase"


@pytest.mark.django_db
def test_password_not_in_db_or_logs(client_for, caplog):
    caplog.set_level(logging.DEBUG)
    c = client_for("operator")
    body = c.post("/api/v1/stego/image/embed",
                  {"cover": upload(png_bytes(96, 96)), "text": "t", "password": SECRET},
                  format="multipart").json()
    stego_id = body["stego_file"]["id"]
    data = b"".join(c.get(f"/api/v1/files/{stego_id}/download").streaming_content) \
        if c.get(f"/api/v1/files/{stego_id}/download").streaming \
        else c.get(f"/api/v1/files/{stego_id}/download").content
    c.post("/api/v1/stego/image/extract", {"stego": upload(data), "password": "wrong-" + SECRET},
           format="multipart")
    blobs = [json.dumps(list(Operation.objects.values()), default=str),
             json.dumps(list(AuditLogEntry.objects.values()), default=str),
             caplog.text]
    for blob in blobs:
        assert SECRET not in blob


def test_scrub_filter_redacts():
    assert scrub({"password": "x", "nested": {"api_key": "y"}, "ok": 1}) == {
        "password": "[REDACTED]", "nested": {"api_key": "[REDACTED]"}, "ok": 1}
    assert "hunter2" not in scrub("login password=hunter2 user=bob")
    rec = logging.LogRecord("t", logging.INFO, "", 0, "token=%s", ("abc",), None)
    SecretScrubFilter().filter(rec)
    out = JsonFormatter().format(rec)
    assert "abc" not in json.loads(out)["msg"] or "token=[REDACTED]" in rec.getMessage()


@pytest.mark.django_db
def test_operation_model_rejects_secret_params(users):
    with pytest.raises(ValidationError):
        Operation.objects.create(kind="EMBED", user=users["operator"], params={"password": "x"})
    with pytest.raises(ValidationError):
        Operation.objects.create(kind="EMBED", user=users["operator"],
                                 result_summary={"deep": [{"secret": "x"}]})
