import pytest


def test_service_root(client):
    resp = client.get("/")
    assert resp.status_code == 200
    assert resp.json()["service"] == "Umbra API"


@pytest.mark.django_db
def test_healthz(client):
    resp = client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


@pytest.mark.django_db
def test_readyz_reports_checks(client):
    resp = client.get("/readyz")
    body = resp.json()
    assert body["checks"]["database"] == "ok"
    assert body["checks"]["storage"] == "ok"


def test_unknown_api_route_returns_404(client):
    assert client.get("/api/v1/does-not-exist").status_code == 404
