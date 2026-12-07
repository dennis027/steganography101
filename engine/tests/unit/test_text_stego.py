"""Zero-width text steganography through the standard pipeline."""

import pytest

from umbra import pipeline
from umbra.core.container import KdfParams
from umbra.core.errors import AuthenticationFailed, NoPayloadFound, UnsupportedMedia
from umbra.text.io import ZW, cover_text, load_text, save_text

FAST = KdfParams(m_kib=8192, t=1, p=1)
COVER = "The quarterly figures look fine. Meeting moved to Thursday, same room."


@pytest.mark.parametrize("password", [None, "zw-Passphrase-1"])
def test_roundtrip_visible_text_unchanged(password):
    res = pipeline.embed(cover_text(COVER), pipeline.Payload.from_text("north gate, 21:00"),
                         "text.zerowidth.v1", password=password, kdf_params=FAST)
    stego = save_text(res.stego)
    assert "".join(c for c in stego if c not in ZW) == COVER
    assert stego != COVER and res.quality.hidden_chars > 0
    out = pipeline.extract(load_text(stego), password=password)
    assert out.text == "north gate, 21:00" and out.integrity_verified
    assert out.algorithm == "text.zerowidth.v1"


def test_wrong_password_and_plain_text():
    res = pipeline.embed(cover_text(COVER), pipeline.Payload.from_text("x"), "text.zerowidth.v1",
                         password="right-pass-123", kdf_params=FAST)
    with pytest.raises(AuthenticationFailed):
        pipeline.extract(load_text(save_text(res.stego)), password="wrong-pass-123")
    with pytest.raises(NoPayloadFound):
        pipeline.extract(load_text(COVER))


def test_cover_strips_existing_zero_width_and_rejects_empty():
    c = cover_text("a​b")
    assert c.text == "ab" and not c.bits.any()
    with pytest.raises(UnsupportedMedia):
        cover_text("   ")
