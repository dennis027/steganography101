import numpy as np
import pytest

from tests.conftest import natural_like
from umbra.core.errors import CapacityExceeded, EmbeddingFailed
from umbra.image.algorithms import block_qim, get_algorithm
from umbra.image.algorithms.block_qim import HAAR2, dct_matrix
from umbra.metrics.image import psnr

QIM = ["image.dct.qim.v1", "image.dwt.haar.qim.v1"]


def test_bases_are_orthonormal():
    for d in (dct_matrix(8), HAAR2):
        assert np.allclose(d @ d.T, np.eye(d.shape[0]))


def test_dct_matches_scipy():
    from scipy.fft import dctn

    x = np.random.default_rng(0).normal(size=(8, 8))
    d = dct_matrix(8)
    assert np.allclose(d @ x @ d.T, dctn(x, norm="ortho"))


@pytest.mark.parametrize("algo_id", QIM)
def test_roundtrip_full_capacity_and_quality(algo_id):
    algo = get_algorithm(algo_id)
    px = natural_like(96, 80)
    cap = algo.capacity_bits(px)
    bits = np.random.default_rng(1).integers(0, 2, cap, dtype=np.uint8)
    out = algo.embed_bits(px, bits)
    assert np.array_equal(algo.extract_bits(out, cap), bits)
    assert psnr(px, out) > 42


@pytest.mark.parametrize("algo_id", QIM)
@pytest.mark.parametrize("n", [1, 3, 5, 77, 500])
def test_prefix_and_partial_units(algo_id, n):
    algo = get_algorithm(algo_id)
    px = natural_like(64, 64)
    bits = np.random.default_rng(n).integers(0, 2, n, dtype=np.uint8)
    out = algo.embed_bits(px, bits)
    assert np.array_equal(algo.extract_bits(out, n), bits)
    if n > 2:
        assert np.array_equal(algo.extract_bits(out, n - 2), bits[:-2])


@pytest.mark.parametrize("algo_id", QIM)
def test_remainder_pixels_untouched(algo_id):
    algo = get_algorithm(algo_id)
    px = natural_like(37, 45)  # not multiples of 8
    b = algo.block  # type: ignore[attr-defined]
    cap = algo.capacity_bits(px)
    assert cap == (37 // b) * (45 // b) * 3 * len(algo.coefficients)  # type: ignore[attr-defined]
    out = algo.embed_bits(px, np.random.default_rng(2).integers(0, 2, cap, dtype=np.uint8))
    assert np.array_equal(out[(37 // b) * b:], px[(37 // b) * b:])
    assert np.array_equal(out[:, (45 // b) * b:], px[:, (45 // b) * b:])


@pytest.mark.parametrize("algo_id", QIM)
@pytest.mark.parametrize("value", [0, 255])
def test_saturated_covers(algo_id, value):
    algo = get_algorithm(algo_id)
    px = np.full((32, 32, 3), value, np.uint8)
    cap = algo.capacity_bits(px)
    bits = np.random.default_rng(3).integers(0, 2, cap, dtype=np.uint8)
    assert np.array_equal(algo.extract_bits(algo.embed_bits(px, bits), cap), bits)


@pytest.mark.robustness
@pytest.mark.parametrize("algo_id", QIM)
def test_tolerates_sparse_unit_noise(algo_id):
    """QIM decisions have a Δ/4 margin; sparse ±1 pixel noise should flip almost nothing."""
    algo = get_algorithm(algo_id)
    rng = np.random.default_rng(4)
    px = natural_like(128, 128)
    cap = algo.capacity_bits(px)
    bits = rng.integers(0, 2, cap, dtype=np.uint8)
    out = algo.embed_bits(px, bits).astype(np.int16)
    noise = rng.integers(-1, 2, out.shape) * (rng.random(out.shape) < 0.1)
    noisy = np.clip(out + noise, 0, 255).astype(np.uint8)
    ber = float(np.mean(algo.extract_bits(noisy, cap) != bits))
    assert ber < 0.005
    # LSB replacement, for contrast, loses ~5% of bits under the same noise.
    lsb = get_algorithm("image.lsb.sequential.v1")
    lbits = rng.integers(0, 2, px.size, dtype=np.uint8)
    lout = lsb.embed_bits(px, lbits).astype(np.int16)
    lnoisy = np.clip(lout + noise, 0, 255).astype(np.uint8)
    assert float(np.mean(lsb.extract_bits(lnoisy, px.size) != lbits)) > 0.03


def test_embedding_failure_is_reported(monkeypatch):
    algo = get_algorithm("image.dct.qim.v1")
    monkeypatch.setattr(block_qim, "MAX_ITERS", 0)
    px = natural_like(32, 32)
    with pytest.raises(EmbeddingFailed):
        algo.embed_bits(px, np.ones(algo.capacity_bits(px), np.uint8))


@pytest.mark.parametrize("algo_id", QIM)
def test_capacity_errors_and_tiny_images(algo_id):
    algo = get_algorithm(algo_id)
    px = natural_like(16, 16)
    cap = algo.capacity_bits(px)
    with pytest.raises(CapacityExceeded):
        algo.embed_bits(px, np.zeros(cap + 1, np.uint8))
    with pytest.raises(CapacityExceeded):
        algo.extract_bits(px, cap + 1)
    tiny = natural_like(1, 1)
    assert algo.capacity_bits(tiny) == 0
    assert algo.extract_bits(tiny, 0).size == 0
