from __future__ import annotations

import io

import numpy as np
import pytest
from PIL import Image
from rest_framework.test import APIClient

from apps.accounts.models import Role, User, UserRole

PASSWORD = "Test-Password-For-Umbra-1"


def make_user(username: str, *roles: str) -> User:
    user = User.objects.create_user(username=username, password=PASSWORD,
                                    email=f"{username}@test.local", full_name=username.title())
    for r in roles:
        UserRole.objects.create(user=user, role=r)
    return user


def png_bytes(h: int = 64, w: int = 64, seed: int = 0, mode: str = "RGB") -> bytes:
    rng = np.random.default_rng(seed)
    arr = rng.integers(0, 256, (h, w, 3), dtype=np.uint8)
    buf = io.BytesIO()
    Image.fromarray(arr).convert(mode).save(buf, format="PNG")
    return buf.getvalue()


def upload(data: bytes, name: str = "cover.png", content_type: str = "image/png"):
    from django.core.files.uploadedfile import SimpleUploadedFile

    return SimpleUploadedFile(name, data, content_type=content_type)


@pytest.fixture
def users(db):
    return {
        "admin": make_user("admin", Role.ADMIN),
        "investigator": make_user("investigator", Role.INVESTIGATOR),
        "operator": make_user("operator", Role.OPERATOR),
        "auditor": make_user("auditor", Role.AUDITOR),
        "norole": make_user("norole"),
    }


@pytest.fixture
def client_for(users):
    def _client(role: str | None) -> APIClient:
        c = APIClient()
        if role is not None:
            c.force_authenticate(users[role])
        return c

    return _client


@pytest.fixture(autouse=True)
def _fast_kdf(monkeypatch):
    """Use cheap (but in-bounds) Argon2 parameters in API tests for speed."""
    from umbra import pipeline
    from umbra.core.container import KdfParams
    from umbra.crypto import kdf

    fast = KdfParams(m_kib=8192, t=1, p=1)
    monkeypatch.setattr(kdf, "DEFAULT_PARAMS", fast)
    monkeypatch.setattr(pipeline, "DEFAULT_PARAMS", fast)
    monkeypatch.setattr(pipeline, "STEALTH_KDF_V1", fast)
