"""Sign-in activity, known devices, new-device and brute-force alerts."""

import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.accounts.models import LoginDevice
from apps.accounts.signin import describe, network_of
from apps.notifications.models import Notification
from tests.conftest import PASSWORD

FIREFOX = "Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0"
PHONE = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
         "(KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")


def _login(username="investigator", password=PASSWORD, ua=FIREFOX, ip="10.1.2.3"):
    c = APIClient(HTTP_USER_AGENT=ua, REMOTE_ADDR=ip)
    r = c.post("/api/v1/auth/login", {"username": username, "password": password}, format="json")
    return c, r


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()
    yield
    cache.clear()


def test_describe_and_network():
    assert describe(FIREFOX) == "Firefox on Linux"
    assert describe(PHONE) == "Safari on iOS"
    assert describe("curl/8.5") == "curl"
    assert describe("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
                    "HeadlessChrome/120.0.0.0 Safari/537.36") == "Headless Chrome on Linux"
    assert describe("Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0 Safari/537.36 "
                    "Edg/120.0") == "Edge on Windows"
    assert describe("") == "Unknown browser"
    assert network_of("192.168.7.99") == "192.168.7.0/24"
    assert network_of("2001:db8:1:2::5") == "2001:db8:1::/48"
    assert network_of("garbage") == "" and network_of(None) == ""


@pytest.mark.django_db
def test_new_device_alert_not_on_first_sign_in(users):
    _login()
    assert LoginDevice.objects.filter(user=users["investigator"]).count() == 1
    assert not Notification.objects.filter(category="security").exists()
    _login(ip="10.1.2.77")  # same browser, same /24: known device
    dev = LoginDevice.objects.get(user=users["investigator"])
    assert dev.sign_ins == 2 and dev.last_ip == "10.1.2.77"
    assert not Notification.objects.filter(category="security").exists()
    _login(ua=PHONE, ip="172.16.0.9")
    n = Notification.objects.get(user=users["investigator"], category="security")
    assert n.title == "New sign-in to your account" and "Safari on iOS" in n.body
    assert "172.16.0.9" in n.body and PASSWORD not in n.body


@pytest.mark.django_db
def test_activity_endpoint_and_forget_device(users):
    _login(password="wrong-guess")
    c, r = _login()
    assert r.status_code == 200
    body = c.get("/api/v1/auth/signins").json()
    outcomes = [h["outcome"] for h in body["history"]]
    assert outcomes[:2] == ["SUCCESS", "FAILURE"]
    assert body["history"][0]["device"] == "Firefox on Linux" and body["history"][0]["method"] == "password"
    assert "wrong-guess" not in str(body)
    dev = body["devices"][0]
    assert dev["label"] == "Firefox on Linux" and dev["network"] == "10.1.2.0/24"
    assert c.delete(f"/api/v1/auth/devices/{dev['id']}").status_code == 204
    assert not LoginDevice.objects.filter(user=users["investigator"]).exists()
    # Token-authenticated clients cannot read account security data.
    tok = c.post("/api/v1/auth/tokens", {"name": "t", "expires_in_days": 7}, format="json").json()
    t = APIClient(HTTP_AUTHORIZATION=f"Bearer {tok['token']}")
    assert t.get("/api/v1/auth/signins").status_code in (401, 403)


@pytest.mark.django_db
def test_lockout_alerts_user_and_admins(users, settings):
    settings.UMBRA_LOGIN_MAX_FAILURES = 3
    for _ in range(3):
        _login(password="bad")
    n = Notification.objects.get(user=users["investigator"], category="security")
    assert n.title == "Your account was locked" and n.level == "critical"
    a = Notification.objects.get(user=users["admin"], category="security")
    assert "investigator locked" in a.title
    _, r = _login()
    assert r.status_code == 423


@pytest.mark.django_db
def test_ip_brute_force_alert_once(users, settings):
    settings.UMBRA_LOGIN_IP_ALERT_THRESHOLD = 4
    settings.UMBRA_LOGIN_MAX_FAILURES = 100
    for i in range(6):
        _login(username=f"ghost{i}", password="x", ip="203.0.113.5")
    alerts = Notification.objects.filter(user=users["admin"], title__contains="203.0.113.5")
    assert alerts.count() == 1 and alerts.get().level == "critical"
    _login(username="ghost", password="x", ip="198.51.100.1")
    assert not Notification.objects.filter(title__contains="198.51.100.1").exists()
