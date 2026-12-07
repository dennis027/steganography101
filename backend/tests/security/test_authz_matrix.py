"""Authorisation matrix (threat model §5): every endpoint × every role."""

import pytest

from tests.conftest import png_bytes, upload

ANON, ADMIN, INV, OP, AUD, NONE = None, "admin", "investigator", "operator", "auditor", "norole"
ALL = [ANON, ADMIN, INV, OP, AUD, NONE]


def _embed_body():
    return {"cover": upload(png_bytes()), "text": "x"}


def _extract_body():
    return {"stego": upload(png_bytes())}


def _capacity_body():
    return {"cover": upload(png_bytes())}


def _audio_body(field, **extra):
    def make():
        from tests.api.test_audio_stego import wav_upload

        return {field: wav_upload(), **extra}

    return make


# (method, path, body factory, roles allowed)
MATRIX = [
    ("get", "/api/v1/auth/me", None, {ADMIN, INV, OP, AUD, NONE}),
    ("get", "/api/v1/algorithms", None, {ADMIN, INV, OP, AUD, NONE}),
    ("post", "/api/v1/stego/image/capacity", _capacity_body, {INV, OP}),
    ("post", "/api/v1/stego/image/embed", _embed_body, {OP}),
    ("post", "/api/v1/stego/image/extract", _extract_body, {INV, OP}),
    ("post", "/api/v1/stego/image/compare", _embed_body, {OP}),
    ("post", "/api/v1/stego/audio/capacity", _audio_body("cover"), {INV, OP}),
    ("post", "/api/v1/stego/audio/embed", _audio_body("cover", text="x"), {OP}),
    ("post", "/api/v1/stego/audio/extract", _audio_body("stego"), {INV, OP}),
    ("post", "/api/v1/stego/video/capacity", lambda: {"cover": upload(png_bytes())}, {INV, OP}),
    ("post", "/api/v1/stego/video/embed", lambda: {"cover": upload(png_bytes()), "text": "x"}, {OP}),
    ("post", "/api/v1/stego/video/extract", lambda: {"stego": upload(png_bytes())}, {INV, OP}),
    ("post", "/api/v1/analysis/image", lambda: {"file": upload(png_bytes())}, {INV, OP}),
    ("post", "/api/v1/analysis/audio", _audio_body("file"), {INV, OP}),
    ("get", "/api/v1/ml/models", None, {ADMIN, INV, OP, AUD, NONE}),
    ("post", "/api/v1/ml/classify", lambda: {"file": upload(png_bytes())}, {INV}),
    ("post", "/api/v1/stego/image/robustness", _capacity_body, {OP}),
    ("get", "/api/v1/stego/robustness/options", None, {ADMIN, INV, OP, AUD, NONE}),
    ("get", "/api/v1/operations", None, {ADMIN, INV, OP, AUD, NONE}),
    ("get", "/api/v1/cases", None, {ADMIN, INV, AUD}),
    ("post", "/api/v1/cases", lambda: {"title": "Matrix case"}, {INV}),
    ("get", "/api/v1/dashboard", None, {ADMIN, INV, OP, AUD, NONE}),
    ("post", "/api/v1/tools/metadata", lambda: {"file": upload(png_bytes())}, {INV, OP}),
    ("post", "/api/v1/tools/hidden", lambda: {"file": upload(png_bytes())}, {INV, OP}),
    ("post", "/api/v1/stego/text/embed", lambda: {"cover": "hello there", "message": "x"}, {OP}),
    ("post", "/api/v1/stego/text/extract", lambda: {"text": "hello"}, {INV, OP}),
    ("get", "/api/v1/admin/users", None, {ADMIN}),
    ("get", "/api/v1/admin/system", None, {ADMIN}),
    ("get", "/api/v1/audit", None, {ADMIN, AUD}),
    ("get", "/api/v1/audit/verify", None, {ADMIN, AUD}),
]


@pytest.mark.django_db
@pytest.mark.parametrize("role", ALL)
@pytest.mark.parametrize(("method", "path", "body", "allowed"), MATRIX,
                         ids=[f"{m.upper()} {p}" for m, p, _, _ in MATRIX])
def test_authz_matrix(client_for, role, method, path, body, allowed):
    c = client_for(role)
    kwargs = {"format": "multipart"} if body else {}
    resp = getattr(c, method)(path, body() if body else None, **kwargs)
    if role is None:
        assert resp.status_code in (401, 403), resp.status_code
    elif role in allowed:
        assert resp.status_code not in (401, 403), (role, resp.status_code, resp.content[:200])
    else:
        assert resp.status_code == 403, (role, resp.status_code)


@pytest.mark.django_db
def test_denials_are_audited(client_for):
    from apps.audit.models import AuditLogEntry

    client_for(AUD).post("/api/v1/stego/image/embed", _embed_body(), format="multipart")
    entry = AuditLogEntry.objects.get(action="authz.denied")
    assert entry.outcome == "DENIED" and entry.actor_label == "auditor"
