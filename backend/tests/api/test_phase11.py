"""Phase 11: dashboard aggregates and user/role administration."""

import pytest

from apps.accounts.models import Role, User
from apps.audit.models import AuditLogEntry
from apps.operations.models import Operation, OperationKind, OperationStatus
from tests.conftest import make_user, png_bytes, upload

PW = "Str0ng-Admin-Set-Passw0rd!"


def _embed(c, text="hello"):
    resp = c.post("/api/v1/stego/image/embed",
                  {"cover": upload(png_bytes(seed=11)), "text": text,
                   "algorithm": "image.lsb.sequential.v1"}, format="multipart")
    assert resp.status_code in (200, 201), resp.content


# --- dashboard ---------------------------------------------------------------------------

@pytest.mark.django_db
def test_dashboard_scope_own_vs_platform(client_for, users):
    _embed(client_for("operator"))
    Operation.objects.create(user=users["investigator"], kind=OperationKind.EMBED,
                             status=OperationStatus.FAILED, error_code="CAPACITY_EXCEEDED")
    op = client_for("operator").get("/api/v1/dashboard").json()
    assert op["scope"] == "own" and op["cases"] is None
    assert op["operations"]["window"] == 1 and op["operations"]["failed_window"] == 0
    assert op["operations"]["algorithms"] == [{"key": "image.lsb.sequential.v1", "count": 1}]
    daily = op["operations"]["daily"]
    assert len(daily) == 14 and daily[-1]["count"] == 1 and sum(d["count"] for d in daily) == 1

    plat = client_for("auditor").get("/api/v1/dashboard").json()
    assert plat["scope"] == "platform"
    assert plat["operations"]["window"] == 2 and plat["operations"]["failed_window"] == 1
    assert plat["operations"]["errors"] == [{"key": "CAPACITY_EXCEEDED", "count": 1}]
    assert plat["cases"]["open"] == 0


@pytest.mark.django_db
def test_dashboard_case_figures_follow_membership(client_for, users):
    inv = client_for("investigator")
    assert inv.post("/api/v1/cases", {"title": "A"}, format="json").status_code == 201
    other = make_user("investigator2", Role.INVESTIGATOR)
    c2 = client_for(None)
    c2.force_authenticate(other)
    assert c2.get("/api/v1/dashboard").json()["cases"]["open"] == 0
    assert inv.get("/api/v1/dashboard").json()["cases"]["open"] == 1
    assert client_for("admin").get("/api/v1/dashboard").json()["cases"]["open"] == 1


@pytest.mark.django_db
def test_dashboard_requires_auth(client_for):
    assert client_for(None).get("/api/v1/dashboard").status_code in (401, 403)


# --- user administration -----------------------------------------------------------------

@pytest.mark.django_db
@pytest.mark.parametrize("role", ["operator", "investigator", "auditor", "norole"])
def test_admin_endpoints_are_admin_only(client_for, users, role):
    c = client_for(role)
    uid = users["operator"].id
    assert c.get("/api/v1/admin/users").status_code == 403
    assert c.post("/api/v1/admin/users", {}, format="json").status_code == 403
    assert c.patch(f"/api/v1/admin/users/{uid}", {}, format="json").status_code == 403
    assert c.post(f"/api/v1/admin/users/{uid}/password", {}, format="json").status_code == 403
    assert c.get("/api/v1/admin/system").status_code == 403


@pytest.mark.django_db
def test_create_user_validates_and_audits_without_password(client_for, users):
    c = client_for("admin")
    weak = c.post("/api/v1/admin/users", {"username": "newbie", "roles": ["OPERATOR"],
                                          "password": "short"}, format="json")
    assert weak.status_code == 400 and "password" in weak.json()["errors"]
    dup = c.post("/api/v1/admin/users", {"username": "OPERATOR", "roles": ["OPERATOR"],
                                         "password": PW}, format="json")
    assert dup.status_code == 400 and "username" in dup.json()["errors"]
    ok = c.post("/api/v1/admin/users", {"username": "newbie", "full_name": "New Bie",
                                        "roles": ["OPERATOR", "INVESTIGATOR"], "password": PW},
                format="json")
    assert ok.status_code == 201, ok.content
    assert ok.json()["roles"] == ["INVESTIGATOR", "OPERATOR"]
    assert User.objects.get(username="newbie").check_password(PW)
    entry = AuditLogEntry.objects.filter(action="admin.user.create").get()
    assert entry.details["username"] == "newbie"
    assert PW not in str(entry.details) and "password" not in entry.details
    listed = c.get("/api/v1/admin/users").json()
    assert "newbie" in [u["username"] for u in listed["results"]]
    assert {r["id"] for r in listed["roles"]} == {"OPERATOR", "INVESTIGATOR", "AUDITOR", "ADMIN"}


@pytest.mark.django_db
def test_update_roles_and_deactivate(client_for, users):
    c = client_for("admin")
    uid = users["operator"].id
    r = c.patch(f"/api/v1/admin/users/{uid}", {"roles": ["AUDITOR"], "full_name": "Op Erator"},
                format="json")
    assert r.status_code == 200 and r.json()["roles"] == ["AUDITOR"]
    assert set(users["operator"].roles.values_list("role", flat=True)) == {"AUDITOR"}
    assert c.patch(f"/api/v1/admin/users/{uid}", {"roles": []}, format="json").status_code == 400
    r = c.patch(f"/api/v1/admin/users/{uid}", {"is_active": False}, format="json")
    assert r.json()["is_active"] is False
    actions = list(AuditLogEntry.objects.filter(action="admin.user.update").order_by("seq")
                   .values_list("details", flat=True))
    assert actions[0]["fields"] == ["full_name", "roles"] and actions[1]["status"] == "inactive"


@pytest.mark.django_db
def test_last_active_admin_is_protected(client_for, users):
    c = client_for("admin")
    me = users["admin"].id
    for body in ({"is_active": False}, {"roles": ["AUDITOR"]}):
        r = c.patch(f"/api/v1/admin/users/{me}", body, format="json")
        assert r.status_code == 409 and r.json()["code"] == "LAST_ADMIN"
    make_user("admin2", Role.ADMIN)
    assert c.patch(f"/api/v1/admin/users/{me}", {"roles": ["AUDITOR"]},
                   format="json").status_code == 200


@pytest.mark.django_db
def test_password_reset_unlocks_and_is_audited(client_for, users):
    from django.utils import timezone

    u = users["operator"]
    u.failed_login_count, u.locked_until = 5, timezone.now()
    u.save()
    c = client_for("admin")
    assert c.post(f"/api/v1/admin/users/{u.id}/password", {"password": "abc"},
                  format="json").status_code == 400
    assert c.post(f"/api/v1/admin/users/{u.id}/password", {"password": PW},
                  format="json").status_code == 204
    u.refresh_from_db()
    assert u.check_password(PW) and u.failed_login_count == 0 and u.locked_until is None
    e = AuditLogEntry.objects.get(action="admin.user.password_reset")
    assert PW not in str(e.details)


@pytest.mark.django_db
def test_system_view_reports_effective_limits(client_for):
    body = client_for("admin").get("/api/v1/admin/system").json()
    names = {lim["name"] for lim in body["limits"]}
    assert "UMBRA_MAX_IMAGE_BYTES" in names and "UMBRA_MAX_SYNC_VIDEO_FRAMES" in names
    assert body["algorithms"] >= 13 and body["models"][0]["sha256"]
    assert "login_max_failures" in body["security"]
