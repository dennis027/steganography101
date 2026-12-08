"""Saved embedding presets: per user, validated against the algorithm registry, secret-free."""

from __future__ import annotations

import pytest


@pytest.mark.django_db
def test_presets_crud_and_isolation(client_for):
    c = client_for("operator")
    body = {"name": "Robust PNG", "media": "image", "algorithm_id": "", "profile": "marked",
            "encrypt": True, "compress": True, "ecc": "medium"}
    from umbra.core.registry import list_algorithms

    body["algorithm_id"] = list_algorithms("image")[0].id
    audio_algo = list_algorithms("audio")[0].id
    r = c.post("/api/v1/presets", body, format="json")
    assert r.status_code == 201, r.content
    assert "password" not in r.json()
    assert c.post("/api/v1/presets", body, format="json").status_code == 400  # duplicate name
    bad = {**body, "name": "x", "algorithm_id": audio_algo}
    assert c.post("/api/v1/presets", bad, format="json").status_code == 400
    assert c.post("/api/v1/presets", {**body, "name": "y", "password": "s3cret"}, format="json").json() \
        .get("password") is None
    listed = c.get("/api/v1/presets?media=image").json()["results"]
    assert [p["name"] for p in listed] == ["Robust PNG", "y"]
    assert c.get("/api/v1/presets?media=audio").json()["results"] == []
    other = client_for("admin")
    assert other.get("/api/v1/presets").status_code == 403
    assert c.delete(f"/api/v1/presets/{listed[0]['id']}").status_code == 204
    assert len(c.get("/api/v1/presets").json()["results"]) == 1
