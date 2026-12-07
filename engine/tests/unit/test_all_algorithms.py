"""Every registered algorithm through the full pipeline (FR-IMG-03, FR-IMG-05)."""

import numpy as np
import pytest

from tests.conftest import encode, natural_like
from umbra import pipeline
from umbra.core import container as c
from umbra.core.errors import (
    AlgorithmMismatch,
    AuthenticationFailed,
    InvalidParameter,
    NoPayloadOrWrongPassword,
    PasswordRequired,
)
from umbra.core.types import Profile
from umbra.image.algorithms import get_algorithm, list_algorithms
from umbra.image.io import load_image, save_png

FAST = c.KdfParams(m_kib=8192, t=1, p=1)
ALGOS = [a.id for a in list_algorithms("image")]
KEYED = {a.id for a in list_algorithms("image") if a.keyed}
MESSAGE = "Rendezvous at the old lighthouse, 03:00. Bring the second key. " * 3


# Robust luma QIM carries 3 bits per 64 pixels: it needs a larger cover for the same message.
LOW_CAPACITY = {"image.dct.luma.qim.v1"}


def cover(algo_id=None):
    n = 256 if algo_id in LOW_CAPACITY else 96
    return load_image(encode(natural_like(n, n, 3, seed=11)))


def roundtrip(res):
    return load_image(save_png(res.stego))


def test_registry_codes_unique_and_stable():
    assert {a.id: a.code for a in list_algorithms("image")} == {
        "image.lsb.sequential.v1": 1, "image.lsb.random.v1": 2, "image.lsb.matching.v1": 3,
        "image.lsb.k2.v1": 4, "image.lsb.k3.v1": 5, "image.lsb.adaptive.v1": 6,
        "image.dct.qim.v1": 7, "image.dwt.haar.qim.v1": 8, "image.dct.luma.qim.v1": 9,
    }


@pytest.mark.parametrize("algo_id", sorted(set(ALGOS) - KEYED))
def test_plain_marked_autodetect(algo_id):
    res = pipeline.embed(cover(algo_id), pipeline.Payload.from_text(MESSAGE), algo_id, with_ssim=False)
    out = pipeline.extract(roundtrip(res))
    assert out.text == MESSAGE and out.algorithm == algo_id


@pytest.mark.parametrize("algo_id", ALGOS)
def test_encrypted_marked_autodetect(algo_id):
    res = pipeline.embed(cover(algo_id), pipeline.Payload.from_text(MESSAGE), algo_id,
                         password="pw-✓", kdf_params=FAST, with_ssim=False)
    stego = roundtrip(res)
    out = pipeline.extract(stego, password="pw-✓")
    assert out.text == MESSAGE and out.algorithm == algo_id and out.encrypted
    with pytest.raises(PasswordRequired):
        pipeline.extract(stego)
    with pytest.raises(AuthenticationFailed):
        pipeline.extract(stego, password="wrong")


@pytest.mark.parametrize("algo_id", ALGOS)
def test_stealth_try_all(algo_id):
    res = pipeline.embed(cover(algo_id), pipeline.Payload.from_text(MESSAGE), algo_id,
                         password="s3cret", profile=Profile.STEALTH, with_ssim=False)
    stego = roundtrip(res)
    out = pipeline.extract(stego, password="s3cret")
    # Without a header, algorithms with identical extractors (random LSB / LSB matching)
    # cannot be told apart: the extractor family is reported.
    assert out.text == MESSAGE and out.profile is Profile.STEALTH
    assert out.algorithm == get_algorithm(algo_id).family
    with pytest.raises(NoPayloadOrWrongPassword):
        pipeline.extract(stego, password="nope", profile=Profile.STEALTH)


@pytest.mark.parametrize("algo_id", sorted(KEYED))
def test_keyed_algorithms_require_password(algo_id):
    with pytest.raises(InvalidParameter):
        pipeline.embed(cover(), pipeline.Payload.from_text("x"), algo_id)


def test_explicit_wrong_algorithm_reports_mismatch():
    res = pipeline.embed(cover(), pipeline.Payload.from_text(MESSAGE), "image.lsb.sequential.v1",
                         with_ssim=False)
    with pytest.raises(AlgorithmMismatch):
        pipeline.extract(roundtrip(res), "image.lsb.random.v1", password="x")


@pytest.mark.parametrize("algo_id", ALGOS)
def test_capacity_report_matches_reality(algo_id):
    """The advertised usable capacity can actually be filled."""
    cov = cover(algo_id)
    rep = pipeline.capacity_report(cov, algo_id, encrypted=True)
    n = rep.usable_bytes - pipeline.Payload.from_text("").metadata_overhead()
    if n <= 0:
        pytest.skip("cover too small for this algorithm")
    data = np.random.default_rng(1).integers(0, 256, n, dtype=np.uint8).tobytes()
    payload = pipeline.Payload.from_file(data, None)
    res = pipeline.embed(cov, payload, algo_id, password="p", kdf_params=FAST,
                         compress=False, with_ssim=False)
    assert pipeline.extract(roundtrip(res), password="p").data == data
