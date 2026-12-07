import pytest
from rest_framework.test import APIClient

from apps.audit.models import AuditLogEntry
from tests.conftest import PASSWORD


@pytest.mark.django_db
def test_login_logout_me_flow(users):
    c = APIClient(enforce_csrf_checks=True)
    csrf = c.get("/api/v1/auth/csrf").json()["csrfToken"]
    resp = c.post("/api/v1/auth/login", {"username": "operator", "password": PASSWORD},
                  format="json", HTTP_X_CSRFTOKEN=csrf)
    assert resp.status_code == 200
    assert resp.json()["roles"] == ["OPERATOR"]
    assert resp.cookies["sessionid"]["httponly"]
    assert resp.cookies["sessionid"]["samesite"] == "Strict"
    csrf = c.cookies["csrftoken"].value
    assert c.get("/api/v1/auth/me").json()["username"] == "operator"
    assert c.post("/api/v1/auth/logout", HTTP_X_CSRFTOKEN=csrf).status_code == 204
    assert c.get("/api/v1/auth/me").status_code in (401, 403)


@pytest.mark.django_db
def test_login_requires_csrf(users):
    c = APIClient(enforce_csrf_checks=True)
    resp = c.post("/api/v1/auth/login", {"username": "operator", "password": PASSWORD},
                  format="json")
    assert resp.status_code == 403


@pytest.mark.django_db
def test_wrong_password_generic_error_and_audited(users):
    c = APIClient()
    resp = c.post("/api/v1/auth/login", {"username": "operator", "password": "nope"}, format="json")
    assert resp.status_code == 401
    assert resp.json()["code"] == "INVALID_CREDENTIALS"
    assert APIClient().get("/api/v1/auth/me").json()["code"] == "NOT_AUTHENTICATED"
    unknown = c.post("/api/v1/auth/login", {"username": "ghost", "password": "nope"}, format="json")
    assert unknown.json()["detail"] == resp.json()["detail"]  # no user enumeration
    assert AuditLogEntry.objects.filter(action="auth.login", outcome="FAILURE").count() == 2


@pytest.mark.django_db
def test_lockout_after_repeated_failures(users, settings):
    settings.UMBRA_LOGIN_MAX_FAILURES = 3
    c = APIClient()
    for _ in range(3):
        c.post("/api/v1/auth/login", {"username": "operator", "password": "bad"}, format="json")
    resp = c.post("/api/v1/auth/login", {"username": "operator", "password": PASSWORD},
                  format="json")
    assert resp.status_code == 423
    assert resp.json()["code"] == "ACCOUNT_LOCKED"


@pytest.mark.django_db
def test_problem_json_shape(users):
    resp = APIClient().get("/api/v1/auth/me")
    body = resp.json()
    assert resp["Content-Type"] == "application/problem+json"
    assert {"type", "title", "status", "code", "detail", "instance", "request_id"} <= set(body)
    assert resp["X-Request-ID"] == body["request_id"]


@pytest.mark.django_db
def test_password_change(users):
    c = APIClient()
    c.force_authenticate(users["operator"])
    bad = c.post("/api/v1/auth/password", {"current_password": "x", "new_password": "y"},
                 format="json")
    assert bad.status_code == 400
    weak = c.post("/api/v1/auth/password", {"current_password": PASSWORD, "new_password": "short"},
                  format="json")
    assert weak.json()["code"] == "VALIDATION_ERROR"
    ok = c.post("/api/v1/auth/password",
                {"current_password": PASSWORD, "new_password": "A-much-Stronger-Passphrase-42"},
                format="json")
    assert ok.status_code == 204
