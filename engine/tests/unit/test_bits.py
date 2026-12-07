import numpy as np
import pytest

from umbra.core.bits import bits_to_bytes, bytes_to_bits


def test_msb_first():
    assert bytes_to_bits(b"\x80").tolist() == [1, 0, 0, 0, 0, 0, 0, 0]
    assert bytes_to_bits(b"\x01").tolist() == [0, 0, 0, 0, 0, 0, 0, 1]


def test_roundtrip():
    data = bytes(range(256))
    assert bits_to_bytes(bytes_to_bits(data)) == data


def test_rejects_partial_byte():
    with pytest.raises(ValueError):
        bits_to_bytes(np.ones(7, dtype=np.uint8))
