import numpy as np
import pytest

from tests.conftest import natural_like
from umbra.core.errors import CapacityExceeded
from umbra.image.algorithms import get_algorithm

ALGO = get_algorithm("image.lsb.sequential.v1")


def test_only_lsbs_change_and_only_prefix():
    px = natural_like(16, 16)
    bits = np.random.default_rng(0).integers(0, 2, 100, dtype=np.uint8)
    out = ALGO.embed_bits(px, bits)
    assert out is not px
    diff = (out.astype(int) - px.astype(int)).reshape(-1)
    assert np.abs(diff).max() <= 1
    assert (diff[100:] == 0).all()
    assert ((px.reshape(-1) >> 1) == (out.reshape(-1) >> 1)).all()


def test_input_not_mutated():
    px = natural_like(8, 8)
    before = px.copy()
    ALGO.embed_bits(px, np.ones(50, np.uint8))
    assert np.array_equal(px, before)


def test_extract_matches():
    px = natural_like(8, 8)
    bits = np.random.default_rng(1).integers(0, 2, px.size, dtype=np.uint8)
    assert np.array_equal(ALGO.extract_bits(ALGO.embed_bits(px, bits), px.size), bits)


def test_capacity_exceeded():
    px = natural_like(4, 4)
    with pytest.raises(CapacityExceeded):
        ALGO.embed_bits(px, np.zeros(px.size + 1, np.uint8))
    with pytest.raises(CapacityExceeded):
        ALGO.extract_bits(px, px.size + 1)
