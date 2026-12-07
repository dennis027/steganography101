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


# --- Algorithm slot layouts (Phase 4). Fixed cover, fixed 700-bit pattern. ---------------
from pathlib import Path  # noqa: E402

from umbra.image.algorithms.permutation import FeistelPermutation  # noqa: E402
from umbra.image.io import load_image  # noqa: E402

GOLDEN_DIR = Path(__file__).parent
GOLDEN_KEY = bytes(range(32))
ALGO_STEGO_SHA256 = {
    "image.lsb.random.v1": "03bd11dca846ed4d43608847334076c6b950e7c691f493e65c54b67016da1cc5",
    "image.lsb.k2.v1": "41b0635b039d1b0519ed62d1991cb679218b58524f73118aa60098f549e462fc",
    "image.lsb.k3.v1": "a50dd2703d102979a66ac74a30a3e877ee0b4ecad5175ed9d778bd0dcf8c3d7b",
    "image.lsb.adaptive.v1": "ceedffaef3239c5bbbf42bc5ea549d596779f8db4a9669b39d460dc35ce8204c",
}


def _algo_cover() -> np.ndarray:
    px = (np.arange(64 * 64 * 3, dtype=np.uint32).reshape(64, 64, 3) * 37 + 11) % 256
    return px.astype(np.uint8)


def _algo_bits() -> np.ndarray:
    raw = np.frombuffer(hashlib.sha256(b"umbra").digest() * 40, np.uint8)
    return np.unpackbits(raw)[:700]


def test_feistel_permutation_v1():
    perm = FeistelPermutation(GOLDEN_KEY, 10000).map(np.arange(8)).tolist()
    assert perm == [4508, 9697, 2040, 5191, 1337, 7402, 1375, 1056]


@pytest.mark.parametrize("algo_id", sorted(ALGO_STEGO_SHA256))
def test_integer_algorithm_layouts(algo_id):
    algo = get_algorithm(algo_id)
    key = GOLDEN_KEY if algo.keyed else None
    out = algo.embed_bits(_algo_cover(), _algo_bits(), key)
    assert hashlib.sha256(out.tobytes()).hexdigest() == ALGO_STEGO_SHA256[algo_id]


@pytest.mark.parametrize("algo_id,fixture", [("image.dct.qim.v1", "dct_qim_v1.png"),
                                             ("image.dwt.haar.qim.v1", "haar_qim_v1.png")])
def test_qim_golden_stego_decodes(algo_id, fixture):
    """Float rounding may differ across BLAS builds, so QIM pins decoding of stored stego images."""
    stego = load_image((GOLDEN_DIR / fixture).read_bytes())
    assert np.array_equal(get_algorithm(algo_id).extract_bits(stego.pixels, 700), _algo_bits())


# --- Audio (Phase 5): sample layout and canonical WAV writer --------------------------------
AUDIO_WAV_SHA256 = {
    "audio.wav.lsb.v1": "681cc325ce51caef2e2104ee9d738f54b4ef12db0352a5b6b12a64463de15b0b",
    "audio.wav.lsb.random.v1": "0eacf441c8f45205fd798bd7e3c8a3b4c3c363c1ddd54938794b6bced91ced89",
}


@pytest.mark.parametrize("algo_id", sorted(AUDIO_WAV_SHA256))
def test_audio_layouts(algo_id):
    from umbra.audio.io import LoadedAudio, save_wav

    s = (np.arange(8000, dtype=np.int64).reshape(4000, 2) * 7919 % 65536 - 32768).astype(np.int16)
    out = get_algorithm(algo_id).embed_bits(s, _algo_bits(), GOLDEN_KEY)
    wav = save_wav(LoadedAudio(out, 8000, 16))
    assert hashlib.sha256(wav).hexdigest() == AUDIO_WAV_SHA256[algo_id]
