import numpy as np
import pytest

from tests.conftest import natural_like
from umbra.core.errors import InvalidParameter
from umbra.image.algorithms import get_algorithm
from umbra.image.algorithms.base import PUBLIC_PREFIX_SLOTS
from umbra.image.algorithms.permutation import FeistelPermutation, keyed_positions

KEY = bytes(range(32))


@pytest.mark.parametrize("domain", [1, 2, 3, 7, 100, 1000, 4097])
def test_feistel_is_a_permutation(domain):
    out = FeistelPermutation(KEY, domain).map(np.arange(domain))
    assert sorted(out.tolist()) == list(range(domain))


def test_feistel_depends_on_key_and_domain():
    a = FeistelPermutation(KEY, 5000).map(np.arange(5000))
    b = FeistelPermutation(b"other-key" * 4, 5000).map(np.arange(5000))
    c = FeistelPermutation(KEY, 5001).map(np.arange(5000))
    assert not np.array_equal(a, b)
    assert not np.array_equal(a, c)


def test_feistel_scatters():
    out = FeistelPermutation(KEY, 100_000).map(np.arange(1000)).astype(np.int64)
    # The first 1000 slots should be spread over the domain, not clustered.
    assert out.max() - out.min() > 90_000
    assert abs(out.mean() - 50_000) < 5_000


def test_keyed_positions_prefix_consistent_and_public_prefix():
    full = np.concatenate(list(keyed_positions(10_000, 3000, KEY, PUBLIC_PREFIX_SLOTS)))
    part = np.concatenate(list(keyed_positions(10_000, 700, KEY, PUBLIC_PREFIX_SLOTS)))
    assert np.array_equal(full[:700], part)
    assert np.array_equal(full[:PUBLIC_PREFIX_SLOTS], np.arange(PUBLIC_PREFIX_SLOTS))
    assert (full[PUBLIC_PREFIX_SLOTS:] >= PUBLIC_PREFIX_SLOTS).all()
    assert len(set(full.tolist())) == full.size


@pytest.mark.parametrize("algo_id", ["image.lsb.random.v1", "image.lsb.matching.v1"])
def test_roundtrip_and_prefix(algo_id):
    algo = get_algorithm(algo_id)
    px = natural_like(40, 40)
    bits = np.random.default_rng(3).integers(0, 2, 3000, dtype=np.uint8)
    out = algo.embed_bits(px, bits, KEY)
    assert np.array_equal(algo.extract_bits(out, 3000, KEY), bits)
    assert np.array_equal(algo.extract_bits(out, 600, KEY), bits[:600])
    # Public prefix readable without a key.
    assert np.array_equal(algo.extract_bits(out, PUBLIC_PREFIX_SLOTS), bits[:PUBLIC_PREFIX_SLOTS])
    # Wrong key gives different bits.
    assert not np.array_equal(algo.extract_bits(out, 3000, b"x" * 32), bits)
    assert np.abs(out.astype(int) - px.astype(int)).max() <= 1


@pytest.mark.parametrize("algo_id", ["image.lsb.random.v1", "image.lsb.matching.v1"])
def test_key_required_beyond_prefix(algo_id):
    algo = get_algorithm(algo_id)
    px = natural_like(16, 16)
    with pytest.raises(InvalidParameter):
        algo.embed_bits(px, np.zeros(PUBLIC_PREFIX_SLOTS + 1, np.uint8))


def test_random_changes_are_spread():
    algo = get_algorithm("image.lsb.random.v1")
    px = natural_like(64, 64)
    bits = np.random.default_rng(4).integers(0, 2, 2000, dtype=np.uint8)
    diff = (algo.embed_bits(px, bits, KEY) != px).reshape(px.shape[0], -1)
    rows_touched = diff.any(axis=1).sum()
    assert rows_touched > 0.9 * px.shape[0]  # sequential LSB would touch ~11 rows


def test_matching_does_not_preserve_upper_bits_and_handles_bounds():
    algo = get_algorithm("image.lsb.matching.v1")
    px = np.zeros((32, 32, 3), np.uint8)
    px[:, 16:] = 255
    bits = np.random.default_rng(5).integers(0, 2, px.size, dtype=np.uint8)
    out = algo.embed_bits(px, bits, KEY)
    assert np.array_equal(algo.extract_bits(out, px.size, KEY), bits)
    d = out.astype(int) - px.astype(int)
    assert (d[:, :16] >= 0).all() and (d[:, 16:] <= 0).all()  # no wrap-around


def test_matching_avoids_pairs_of_values_artefact():
    """LSB replacement equalises histogram pairs (2k, 2k+1); ±1 matching only smooths.

    On a geometric histogram (natural-image-like slope) the cover has an
    imbalance of about (1-q)/(1+q) between pair members. Replacement erases it
    (the chi-square signature); matching keeps it.
    """
    rng = np.random.default_rng(6)
    px = np.minimum(rng.geometric(0.15, (600, 600, 3)) + 20, 255).astype(np.uint8)
    bits = rng.integers(0, 2, px.size, dtype=np.uint8)
    rep = get_algorithm("image.lsb.random.v1").embed_bits(px, bits, KEY)
    mat = get_algorithm("image.lsb.matching.v1").embed_bits(px, bits, KEY)

    def pair_imbalance(img: np.ndarray) -> float:
        h = np.bincount(img.reshape(-1), minlength=256).astype(float)
        return float(np.abs(h[0::2] - h[1::2]).sum() / h.sum())

    assert pair_imbalance(px) > 0.06
    assert pair_imbalance(rep) < 0.015
    assert pair_imbalance(mat) > 0.05
