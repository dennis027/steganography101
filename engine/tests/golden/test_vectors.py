"""Golden vectors pin the on-carrier format (spec 04 §10). A failure here means the
format changed: bump the container version instead of editing these values."""

import hashlib

import numpy as np
import pytest

from umbra import pipeline
from umbra.core.bits import bits_to_bytes
from umbra.image.algorithms import get_algorithm
from umbra.image.io import LoadedImage

SEQ = "image.lsb.sequential.v1"

FRAME_V1_TEXT = (
    "554d425201000001000000000000004d25fc8331fc5caaf4010100002e030008000000000000001604"
    "0020d074bd208dcd75cf1478ba752ee542e5e5f5c70e1f24e7a06c25a1f2093746ed00000016556d62"
    "726120676f6c64656e20766563746f72207631"
)
STEGO_SHA256 = "caebe2cf8046dc87efed6823f21a46e01d2a72162f974e77b2d214d138cf702c"


def golden_cover() -> LoadedImage:
    px = ((np.arange(24 * 24 * 3, dtype=np.uint32).reshape(24, 24, 3) * 37 + 11) % 256)
    return LoadedImage(px.astype(np.uint8), None, "PNG", "RGB")


@pytest.mark.req("FR-CORE-01")
def test_sequential_text_frame_v1():
    res = pipeline.embed(golden_cover(), pipeline.Payload.from_text("Umbra golden vector v1"), SEQ)
    frame = bits_to_bytes(get_algorithm(SEQ).extract_bits(res.stego.pixels, res.frame_bytes * 8))
    assert frame.hex() == FRAME_V1_TEXT
    assert hashlib.sha256(res.stego.pixels.tobytes()).hexdigest() == STEGO_SHA256


def test_golden_frame_decodes():
    res = pipeline.embed(golden_cover(), pipeline.Payload.from_text("Umbra golden vector v1"), SEQ)
    assert pipeline.extract(res.stego).text == "Umbra golden vector v1"
