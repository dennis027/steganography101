"""Getting-started checklist: steps depend on role and tick only from real records."""

from __future__ import annotations

import pytest

from apps.audit import services as audit
from apps.operations.models import Operation, OperationKind, OperationStatus


@pytest.mark.django_db
def test_steps_follow_role_and_records(client_for, users):
    op = client_for("operator").get("/api/v1/auth/onboarding").json()
    keys = [s["key"] for s in op["steps"]]
    assert keys == ["embed", "extract", "compare", "preset", "2fa"] and op["done"] == 0
    Operation.objects.create(user=users["operator"], kind=OperationKind.EMBED, status=OperationStatus.FAILED)
    assert client_for("operator").get("/api/v1/auth/onboarding").json()["done"] == 0  # failures do not count
    Operation.objects.create(user=users["operator"],
                            kind=OperationKind.EMBED, status=OperationStatus.SUCCEEDED)
    after = client_for("operator").get("/api/v1/auth/onboarding").json()
    assert after["done"] == 1 and after["steps"][0]["done"] is True

    aud = client_for("auditor").get("/api/v1/auth/onboarding").json()
    assert [s["key"] for s in aud["steps"]] == ["verify-audit", "export-audit", "2fa"]
    audit.record("audit.verify", actor=users["auditor"])
    assert client_for("auditor").get("/api/v1/auth/onboarding").json()["done"] == 1
    inv = [s["key"] for s in client_for("investigator").get("/api/v1/auth/onboarding").json()["steps"]]
    assert inv[:2] == ["analyse", "batch"] and "users" not in inv
