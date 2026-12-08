"""Split deployment: CORS for the Pages origin, health check, DATABASE_URL, proxy hops, admin bootstrap."""

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import RequestFactory
from rest_framework.test import APIClient

from apps.accounts.models import Role, User
from apps.common.permissions import client_ip
from config.settings.base import database_from_url
from tests.conftest import PASSWORD

PAGES = "https://someone.github.io"


@pytest.fixture
def split(settings):
    settings.UMBRA_FRONTEND_ORIGINS = [PAGES]
    settings.CSRF_TRUSTED_ORIGINS = [PAGES]
    return settings


def test_preflight_allows_only_the_frontend_origin(split):
    c = APIClient()
    r = c.options("/api/v1/auth/login", HTTP_ORIGIN=PAGES, HTTP_ACCESS_CONTROL_REQUEST_METHOD="POST",
                  HTTP_ACCESS_CONTROL_REQUEST_HEADERS="content-type,x-csrftoken")
    assert r.status_code == 204
    assert r["Access-Control-Allow-Origin"] == PAGES
    assert r["Access-Control-Allow-Credentials"] == "true"
    assert "X-CSRFToken" in r["Access-Control-Allow-Headers"]
    other = c.options("/api/v1/auth/login", HTTP_ORIGIN="https://evil.example",
                      HTTP_ACCESS_CONTROL_REQUEST_METHOD="POST")
    assert "Access-Control-Allow-Origin" not in other


@pytest.mark.django_db
def test_cross_origin_login_with_token_from_body(split, users):
    c = APIClient(enforce_csrf_checks=True)
    token = c.get("/api/v1/auth/csrf", HTTP_ORIGIN=PAGES).json()["csrfToken"]
    r = c.post("/api/v1/auth/login", {"username": "investigator", "password": PASSWORD}, format="json",
               HTTP_ORIGIN=PAGES, HTTP_X_CSRFTOKEN=token, secure=True)
    assert r.status_code == 200, r.content
    assert r["Access-Control-Allow-Origin"] == PAGES
    assert "Content-Disposition" in r["Access-Control-Expose-Headers"]
    # A page on another origin is refused by the CSRF Origin check even with a valid token.
    c2 = APIClient(enforce_csrf_checks=True)
    token2 = c2.get("/api/v1/auth/csrf").json()["csrfToken"]
    r2 = c2.post("/api/v1/auth/login", {"username": "investigator", "password": PASSWORD}, format="json",
                 HTTP_ORIGIN="https://evil.example", HTTP_X_CSRFTOKEN=token2, secure=True)
    assert r2.status_code == 403


def test_no_cors_headers_when_not_configured(settings):
    settings.UMBRA_FRONTEND_ORIGINS = []
    r = APIClient().get("/healthz", HTTP_ORIGIN=PAGES)
    assert "Access-Control-Allow-Origin" not in r


def test_healthz_ignores_unknown_host(settings):
    settings.ALLOWED_HOSTS = ["api.example"]
    assert APIClient().get("/healthz", HTTP_HOST="10.0.0.7:10000").status_code == 200
    assert APIClient().get("/readyz", HTTP_HOST="10.0.0.7:10000").status_code == 400


def test_database_url_parsing():
    db = database_from_url("postgresql://umbra:p%40ss@dpg-abc.oregon-postgres.render.com:5433/umbra_db?sslmode=require")
    assert db["USER"] == "umbra" and db["PASSWORD"] == "p@ss"
    assert db["HOST"] == "dpg-abc.oregon-postgres.render.com" and db["PORT"] == "5433"
    assert db["NAME"] == "umbra_db" and db["OPTIONS"] == {"sslmode": "require"}
    assert database_from_url("postgres://u:p@h/d")["PORT"] == "5432"
    with pytest.raises(RuntimeError):
        database_from_url("mysql://u:p@h/d")


def test_client_ip_proxy_hops(settings):
    rf = RequestFactory()
    req = rf.get("/", HTTP_X_FORWARDED_FOR="6.6.6.6, 203.0.113.9, 10.0.0.2", REMOTE_ADDR="10.0.0.3")
    settings.UMBRA_PROXY_HOPS = 1
    assert client_ip(req) == "10.0.0.2"
    settings.UMBRA_PROXY_HOPS = 2
    assert client_ip(req) == "203.0.113.9"  # spoofed 6.6.6.6 on the left is never used
    settings.UMBRA_PROXY_HOPS = 5
    assert client_ip(req) == "6.6.6.6"


@pytest.mark.django_db
def test_bootstrap_admin(monkeypatch, capsys):
    monkeypatch.delenv("UMBRA_ADMIN_USERNAME", raising=False)
    call_command("bootstrap_admin")
    assert not User.objects.exists()
    monkeypatch.setenv("UMBRA_ADMIN_USERNAME", "chief")
    monkeypatch.setenv("UMBRA_ADMIN_PASSWORD", "short")
    with pytest.raises(CommandError, match="too weak"):
        call_command("bootstrap_admin")
    monkeypatch.setenv("UMBRA_ADMIN_PASSWORD", "Correct-Horse-Battery-77")
    call_command("bootstrap_admin")
    u = User.objects.get(username="chief")
    assert u.check_password("Correct-Horse-Battery-77") and u.roles.filter(role=Role.ADMIN).exists()
    call_command("bootstrap_admin")  # idempotent
    assert User.objects.count() == 1
    assert "Correct-Horse-Battery-77" not in capsys.readouterr().out
