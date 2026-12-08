"""Phase 12: the runtime DB role cannot rewrite history even without the triggers."""

import uuid

import pytest
from django.core.management import call_command
from django.db import connection, transaction

from apps.audit import services as audit


@pytest.fixture
def app_role(monkeypatch):
    name = f"umbra_app_t{uuid.uuid4().hex[:8]}"
    monkeypatch.setenv("UMBRA_DB_APP_USER", name)
    monkeypatch.setenv("UMBRA_DB_APP_PASSWORD", uuid.uuid4().hex + uuid.uuid4().hex)
    call_command("setup_db_roles", stdout=open("/dev/null", "w"))  # noqa: SIM115
    return name


def _as(role, statement, params=None):
    """Run one statement as `role` inside a savepoint (rolled back afterwards)."""
    with transaction.atomic():
        raw = connection.connection.cursor()
        raw.execute(f'SET LOCAL ROLE "{role}"')
        try:
            raw.execute(statement, params)
            return raw.fetchall() if raw.description else None
        finally:
            transaction.set_rollback(True)


@pytest.mark.django_db
def test_runtime_role_is_append_only_on_audit_and_custody(app_role, users):
    entry = audit.record("test.event", actor=users["admin"])
    assert _as(app_role, "SELECT count(*) FROM audit_auditlogentry")[0][0] >= 1
    for stmt in ("UPDATE audit_auditlogentry SET action = 'x' WHERE seq = %s",
                 "DELETE FROM audit_auditlogentry WHERE seq = %s"):
        with pytest.raises(Exception) as exc:
            _as(app_role, stmt, [entry.seq])
        assert "permission denied" in str(exc.value)
    for stmt in ("UPDATE cases_custodyevent SET notes = 'x'", "DELETE FROM cases_custodyevent",
                 "TRUNCATE cases_custodyevent", "DELETE FROM django_migrations",
                 "UPDATE cases_casecomment SET body = 'x'", "DELETE FROM cases_casecomment",
                 "DROP TRIGGER IF EXISTS audit_append_only ON audit_auditlogentry",
                 "CREATE TABLE public.sneaky (id int)"):
        with pytest.raises(Exception) as exc:
            _as(app_role, stmt)
        assert "permission denied" in str(exc.value) or "must be owner" in str(exc.value), stmt


@pytest.mark.django_db
def test_runtime_role_can_do_normal_work(app_role, users):
    _as(app_role, "UPDATE accounts_user SET full_name = full_name WHERE username = 'admin'")
    _as(app_role, "SELECT 1 FROM cases_custodyevent LIMIT 1")
    _as(app_role, "SELECT 1 FROM cases_casecomment LIMIT 1")
    _as(app_role, "UPDATE cases_casetask SET title = title")
    rows = _as(app_role, "SELECT rolsuper, rolcreaterole, rolcreatedb FROM pg_roles "
                         "WHERE rolname = current_user")
    assert rows == [(False, False, False)]


@pytest.mark.django_db
def test_command_refuses_weak_or_owner_credentials(monkeypatch):
    from django.core.management.base import CommandError

    monkeypatch.setenv("UMBRA_DB_APP_USER", "umbra_app_weak")
    monkeypatch.setenv("UMBRA_DB_APP_PASSWORD", "short")
    with pytest.raises(CommandError):
        call_command("setup_db_roles")
    monkeypatch.setenv("UMBRA_DB_APP_PASSWORD", "x" * 32)
    monkeypatch.setenv("UMBRA_DB_APP_USER", connection.settings_dict["USER"])
    with pytest.raises(CommandError):
        call_command("setup_db_roles")
