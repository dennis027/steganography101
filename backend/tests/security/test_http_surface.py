"""Phase 12: the HTTP surface answers in the API's own format and leaks nothing."""

import pytest


@pytest.mark.django_db
@pytest.mark.parametrize("path", ["/api/v1/nope", "/api/v2/cases", "/api/v1/files/not-a-uuid/download",
                                  "/api/../etc/passwd"])
def test_unknown_api_paths_are_problem_json(client_for, path):
    r = client_for("operator").get(path)
    assert r.status_code == 404
    assert r["Content-Type"].startswith("application/problem+json")
    assert b"URLconf" not in r.content and b"Traceback" not in r.content


@pytest.mark.django_db
def test_schema_requires_sign_in(client_for):
    assert client_for(None).get("/api/schema/").status_code in (401, 403)
    assert client_for("operator").get("/api/schema/").status_code == 200
    assert client_for("operator").get("/api/docs/").status_code == 404


@pytest.mark.django_db
def test_wrong_method_is_problem_json(client_for):
    r = client_for("admin").delete("/api/v1/dashboard")
    assert r.status_code == 405 and r["Content-Type"].startswith("application/problem+json")


@pytest.mark.django_db
def test_server_error_handler_is_problem_json(rf):
    from apps.common.views import handler500

    r = handler500(rf.get("/api/v1/x"))
    assert r.status_code == 500 and b"INTERNAL_ERROR" in r.content
