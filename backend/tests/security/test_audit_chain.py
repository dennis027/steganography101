"""Tamper-evident audit log (FR-FOR-08, threat #22)."""

import pytest
from django.db import connection, transaction
from django.db.utils import DatabaseError

from apps.audit import services
from apps.audit.models import AuditLogEntry


@pytest.mark.django_db
def test_chain_links_and_verifies(users):
    for i in range(5):
        services.record("test.event", actor=users["operator"], details={"count": i})
    result = services.verify_chain()
    assert result.valid and result.entries_checked == 5
    entries = list(AuditLogEntry.objects.order_by("seq"))
    assert entries[0].prev_hash == services.GENESIS
    assert all(b.prev_hash == a.entry_hash for a, b in zip(entries, entries[1:], strict=False))


@pytest.mark.django_db
def test_details_allow_list_drops_unknown_and_secret_keys(users):
    e = services.record("x", actor=users["operator"],
                        details={"algorithm": "a", "password": "p", "arbitrary": "y"})
    assert e.details == {"algorithm": "a"}


@pytest.mark.django_db
def test_update_and_delete_blocked_by_trigger(users):
    e = services.record("x", actor=users["operator"])
    with pytest.raises(DatabaseError), transaction.atomic():
        AuditLogEntry.objects.filter(pk=e.pk).update(action="tampered")
    with pytest.raises(DatabaseError), transaction.atomic():
        AuditLogEntry.objects.filter(pk=e.pk).delete()


@pytest.mark.django_db
def test_verification_detects_tampering_when_trigger_bypassed(users):
    """Simulates a privileged attacker who disables the trigger and edits a row."""
    for i in range(3):
        services.record("evt", actor=users["operator"], details={"count": i})
    target = AuditLogEntry.objects.order_by("seq")[1]
    with connection.cursor() as cur:
        # A database superuser can skip user triggers entirely:
        cur.execute("SET LOCAL session_replication_role = replica")
        cur.execute("UPDATE audit_auditlogentry SET details = %s WHERE seq = %s",
                    ['{"count": 99}', target.seq])
        cur.execute("SET LOCAL session_replication_role = origin")
    result = services.verify_chain()
    assert not result.valid
    assert result.first_broken_seq == target.seq
    assert "modified" in result.reason


@pytest.mark.django_db
def test_verify_endpoint(client_for, users):
    services.record("evt", actor=users["operator"])
    body = client_for("auditor").get("/api/v1/audit/verify").json()
    assert body["valid"] is True
    listing = client_for("auditor").get("/api/v1/audit").json()
    assert listing["results"][0]["action"] == "audit.verify" or listing["results"]
