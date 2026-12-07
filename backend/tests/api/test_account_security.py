"""Account security: TOTP 2FA, recovery codes, two-step sign-in, sessions and API tokens."""

from __future__ import annotations

import time

import pytest
from django.contrib.sessions.models import Session
from rest_framework.test import APIClient

from apps.accounts.models import ApiToken, TwoFactor, UserSession
from apps.accounts.security import decrypt_secret, hotp, totp, verify_totp
from apps.audit.models import AuditLogEntry
from tests.conftest import PASSWORD

LOGIN = "/api/v1/auth/login"


def signed_in(username: str) -> APIClient:
    c = APIClient()
    r = c.post(LOGIN, {"username": username, "password": PASSWORD}, format="json")
    assert r.status_code == 200, r.content
    return c


def test_hotp_and_totp_match_the_rfc_vectors():
    key = b"12345678901234567890"
    # RFC 4226 appendix D
    assert [hotp(key, i) for i in range(3)] == ["755224", "287082", "359152"]
    # RFC 6238 appendix B (SHA-1, 8 digits truncated to the last 6)
    assert totp(key, 59) == "287082" and totp(key, 1111111109) == "081804"
    step = verify_totp(key, "287082", last_step=0, at=59)
    assert step == 1 and verify_totp(key, "287082", last_step=step, at=59) is None  # no replay


def _enrol(c: APIClient) -> tuple[bytes, list[str]]:
    setup = c.post("/api/v1/auth/2fa/setup").json()
    assert setup["otpauth_uri"].startswith("otpauth://totp/Umbra%3A") and len(setup["secret"]) == 32
    secret = decrypt_secret(TwoFactor.objects.get().secret_enc)
    assert c.post("/api/v1/auth/2fa/confirm", {"code": "000000"}, format="json").status_code == 400
    r = c.post("/api/v1/auth/2fa/confirm", {"code": totp(secret)}, format="json")
    assert r.status_code == 200 and r.json()["enabled"] and len(r.json()["recovery_codes"]) == 10
    return secret, r.json()["recovery_codes"]


@pytest.mark.django_db
def test_two_factor_enrolment_and_two_step_sign_in(users):
    c = signed_in("operator")
    secret, codes = _enrol(c)
    tf = TwoFactor.objects.get()
    assert codes[0] not in str(tf.recovery_hashes) and str(secret) not in tf.secret_enc

    fresh = APIClient()
    step1 = fresh.post(LOGIN, {"username": "operator", "password": PASSWORD}, format="json")
    assert step1.json() == {"mfa_required": True}
    assert fresh.get("/api/v1/auth/me").status_code == 403  # not signed in yet
    assert fresh.post("/api/v1/auth/login/verify", {"code": "123456"}, format="json").status_code == 401
    # The code used to confirm enrolment cannot be replayed; the next time step can be used.
    ok = fresh.post("/api/v1/auth/login/verify", {"code": totp(secret, time.time() + 30)}, format="json")
    assert ok.status_code == 200 and ok.json()["two_factor"] is True
    assert fresh.get("/api/v1/auth/me").status_code == 200
    assert AuditLogEntry.objects.filter(action="auth.login", details__method="totp").exists()

    # A recovery code works once.
    other = APIClient()
    other.post(LOGIN, {"username": "operator", "password": PASSWORD}, format="json")
    used = other.post("/api/v1/auth/login/verify", {"code": codes[0].upper()}, format="json")
    assert used.status_code == 200
    again = APIClient()
    again.post(LOGIN, {"username": "operator", "password": PASSWORD}, format="json")
    assert again.post("/api/v1/auth/login/verify", {"code": codes[0]}, format="json").status_code == 401
    assert c.get("/api/v1/auth/2fa").json()["recovery_codes_left"] == 9

    # Verify without a password step is refused.
    assert APIClient().post("/api/v1/auth/login/verify", {"code": totp(secret)},
                            format="json").json()["code"] == "MFA_EXPIRED"


@pytest.mark.django_db
def test_disable_needs_password_and_code_and_admin_can_reset(users, client_for):
    c = signed_in("operator")
    secret, _ = _enrol(c)
    bad = c.post("/api/v1/auth/2fa/disable", {"password": "wrong", "code": totp(secret, time.time() + 30)},
                 format="json")
    assert bad.status_code == 400
    _enrol_again = c.post("/api/v1/auth/2fa/setup")
    assert _enrol_again.status_code == 409
    admin = signed_in("admin")
    r = admin.post(f"/api/v1/admin/users/{users['operator'].id}/reset-2fa")
    assert r.status_code == 200 and r.json()["two_factor"] is False
    assert not TwoFactor.objects.exists()


@pytest.mark.django_db
def test_sessions_are_listed_and_revocable(users):
    a = signed_in("investigator")
    b = signed_in("investigator")
    rows = a.get("/api/v1/auth/sessions").json()["results"]
    assert len(rows) == 2 and sum(r["current"] for r in rows) == 1
    other = next(r for r in rows if not r["current"])
    current = next(r for r in rows if r["current"])
    assert a.delete(f"/api/v1/auth/sessions/{current['id']}").status_code == 400
    assert a.delete(f"/api/v1/auth/sessions/{other['id']}").status_code == 204
    assert b.get("/api/v1/auth/me").status_code == 403  # b was signed out
    c = signed_in("investigator")
    assert a.post("/api/v1/auth/sessions/revoke-others").json()["revoked"] == 1
    assert c.get("/api/v1/auth/me").status_code == 403
    a.post("/api/v1/auth/logout")
    assert not UserSession.objects.filter(user=users["investigator"]).exists()


@pytest.mark.django_db
def test_password_change_signs_out_other_sessions(users):
    a, b = signed_in("auditor"), signed_in("auditor")
    r = a.post("/api/v1/auth/password", {"current_password": PASSWORD,
                                         "new_password": "A-New-Long-Passphrase-77"}, format="json")
    assert r.status_code == 204
    assert a.get("/api/v1/auth/me").status_code == 200 and b.get("/api/v1/auth/me").status_code == 403
    assert Session.objects.count() == 1


@pytest.mark.django_db
def test_profile_update(users):
    c = signed_in("operator")
    r = c.patch("/api/v1/auth/me", {"full_name": "  Oscar Operator ", "email": "o@example.org"},
                format="json")
    assert r.status_code == 200 and r.json()["full_name"] == "Oscar Operator"
    assert c.patch("/api/v1/auth/me", {"email": "not-an-email"}, format="json").status_code == 400


@pytest.mark.django_db
def test_api_tokens(users):
    c = signed_in("operator")
    r = c.post("/api/v1/auth/tokens", {"name": "CI pipeline", "expires_in_days": 30}, format="json")
    assert r.status_code == 201
    raw = r.json()["token"]
    assert raw.startswith("umb_") and raw not in str(ApiToken.objects.values_list())
    listed = c.get("/api/v1/auth/tokens").json()["results"]
    assert "token" not in listed[0] and listed[0]["state"] == "active"

    bearer = APIClient()
    bearer.credentials(HTTP_AUTHORIZATION=f"Bearer {raw}")
    assert bearer.get("/api/v1/auth/me").json()["username"] == "operator"
    assert bearer.get("/api/v1/operations").status_code == 200
    assert bearer.get("/api/v1/audit").status_code == 403  # roles still apply
    # Tokens cannot manage account security.
    assert bearer.post("/api/v1/auth/tokens", {"name": "x"}, format="json").status_code == 403
    assert bearer.post("/api/v1/auth/2fa/setup").status_code == 403
    assert bearer.post("/api/v1/auth/password", {"current_password": PASSWORD,
                                                 "new_password": "Another-Long-Pass-88"},
                       format="json").status_code == 403
    assert ApiToken.objects.get().last_used_at is not None

    assert c.delete(f"/api/v1/auth/tokens/{listed[0]['id']}").json()["state"] == "revoked"
    assert bearer.get("/api/v1/auth/me").status_code in (401, 403)
    wrong = APIClient()
    wrong.credentials(HTTP_AUTHORIZATION=f"Bearer {raw[:-2]}xx")
    assert wrong.get("/api/v1/auth/me").status_code in (401, 403)
    assert c.post("/api/v1/auth/tokens", {"name": "x", "expires_in_days": 5000},
                  format="json").status_code == 400


@pytest.mark.django_db
def test_admin_endpoints_refuse_tokens(users):
    c = signed_in("admin")
    raw = c.post("/api/v1/auth/tokens", {"name": "ops"}, format="json").json()["token"]
    bearer = APIClient()
    bearer.credentials(HTTP_AUTHORIZATION=f"Bearer {raw}")
    assert bearer.get("/api/v1/admin/users").status_code == 403
