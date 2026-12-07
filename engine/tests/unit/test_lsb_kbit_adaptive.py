import numpy as np
import pytest

from tests.conftest import natural_like
from umbra.core.errors import CapacityExceeded
from umbra.image.algorithms import get_algorithm
from umbra.image.algorithms.lsb_adaptive import carrier_mask
from umbra.metrics.image import psnr


@pytest.mark.parametrize("algo_id,k", [("image.lsb.k2.v1", 2), ("image.lsb.k3.v1", 3)])
def test_kbit_roundtrip_capacity_and_error_bound(algo_id, k):
    algo = get_algorithm(algo_id)
    px = natural_like(32, 32)
    assert algo.capacity_bits(px) == px.size * k
    bits = np.random.default_rng(k).integers(0, 2, px.size * k, dtype=np.uint8)
    out = algo.embed_bits(px, bits)
    assert np.array_equal(algo.extract_bits(out, bits.size), bits)
    assert np.abs(out.astype(int) - px.astype(int)).max() <= 2 ** (k - 1)  # OPAP bound


@pytest.mark.parametrize("algo_id", ["image.lsb.k2.v1", "image.lsb.k3.v1"])
@pytest.mark.parametrize("n", [1, 2, 5, 7, 100])
def test_kbit_partial_channel_keeps_other_bits_and_prefix(algo_id, n):
    algo = get_algorithm(algo_id)
    px = natural_like(8, 8)
    bits = np.random.default_rng(n).integers(0, 2, n, dtype=np.uint8)
    out = algo.embed_bits(px, bits)
    assert np.array_equal(algo.extract_bits(out, n), bits)
    k = algo.k  # type: ignore[attr-defined]
    n_ch = -(-n // k)
    assert np.array_equal(out.reshape(-1)[n_ch:], px.reshape(-1)[n_ch:])
    # Bits of the last channel beyond the payload are unchanged.
    full_before = algo.extract_bits(px, n_ch * k)
    full_after = algo.extract_bits(out, n_ch * k)
    assert np.array_equal(full_before[n:], full_after[n:])


def test_kbit_psnr_ordering_at_full_capacity():
    px = natural_like(64, 64)
    rng = np.random.default_rng(9)
    vals = {}
    for algo_id, k in [("image.lsb.sequential.v1", 1), ("image.lsb.k2.v1", 2), ("image.lsb.k3.v1", 3)]:
        algo = get_algorithm(algo_id)
        out = algo.embed_bits(px, rng.integers(0, 2, px.size * k, dtype=np.uint8))
        vals[k] = psnr(px, out)
    assert vals[1] > vals[2] > vals[3]
    assert vals[2] > 44 and vals[3] > 38


def test_kbit_saturated_values_stay_in_range():
    algo = get_algorithm("image.lsb.k3.v1")
    px = np.zeros((8, 8, 3), np.uint8)
    px[4:] = 255
    bits = np.random.default_rng(1).integers(0, 2, px.size * 3, dtype=np.uint8)
    out = algo.embed_bits(px, bits)
    assert np.array_equal(algo.extract_bits(out, bits.size), bits)


def test_adaptive_skips_flat_regions_and_roundtrips():
    algo = get_algorithm("image.lsb.adaptive.v1")
    px = natural_like(64, 64)
    px[:, :32] = 128  # flat left half
    cap = algo.capacity_bits(px)
    assert 0 < cap < px.size
    bits = np.random.default_rng(2).integers(0, 2, cap, dtype=np.uint8)
    out = algo.embed_bits(px, bits)
    assert np.array_equal(algo.extract_bits(out, cap), bits)
    assert np.array_equal(algo.extract_bits(out, 100), bits[:100])
    # Flat region (away from the boundary) untouched.
    assert np.array_equal(out[:, :30], px[:, :30])
    # Carrier set is invariant under embedding (computed from the 7 MSBs).
    assert np.array_equal(carrier_mask(out), carrier_mask(px))


def test_adaptive_flat_image_has_no_capacity():
    algo = get_algorithm("image.lsb.adaptive.v1")
    px = np.full((32, 32, 3), 77, np.uint8)
    assert algo.capacity_bits(px) == 0
    with pytest.raises(CapacityExceeded):
        algo.embed_bits(px, np.ones(1, np.uint8))
