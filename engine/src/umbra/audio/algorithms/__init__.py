"""Audio embedding algorithms (PCM WAV samples).

Slots are the samples in interleaved order (frame-major, then channel), which is
the order they are stored in the file. Bit *i* sets the least significant bit
of the sample at slot *i*. Both algorithms work for every supported sample
width because they only touch bit 0 (two's complement for signed samples,
offset binary for 8-bit).

* ``audio.wav.lsb.v1`` (code 32): sequential.
* ``audio.wav.lsb.random.v1`` (code 33): keyed Feistel permutation of slots,
  identity on the first ``PUBLIC_PREFIX_SLOTS`` slots, exactly as for images.

See docs/algorithms/audio-wav-lsb.md.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import ClassVar

import numpy as np
import numpy.typing as npt

from ...core.algorithm import PUBLIC_PREFIX_SLOTS, Bits, Carrier, CarrierAlgorithm
from ...core.registry import register
from ...image.algorithms.permutation import keyed_positions


def _set_lsb(values: Carrier, bits: Bits) -> Carrier:
    one = values.dtype.type(1)
    out: Carrier = (values & ~one) | bits.astype(values.dtype)
    return out


class SequentialSampleLSB(CarrierAlgorithm):
    id: ClassVar[str] = "audio.wav.lsb.v1"
    code: ClassVar[int] = 32
    media: ClassVar[str] = "audio"
    domain: ClassVar[str] = "time"
    name: ClassVar[str] = "Sample LSB"
    summary: ClassVar[str] = (
        "Replaces the least significant bit of each PCM sample in file order. One bit per "
        "sample; noise at about −98 dBFS for 16-bit audio. Detectable statistically; fragile "
        "to any re-encoding."
    )

    def capacity_bits(self, pixels: Carrier) -> int:
        return int(pixels.size)

    def embed_bits(self, pixels: Carrier, bits: Bits, key: bytes | None = None) -> Carrier:
        self._check_capacity(pixels, bits.size)
        flat = pixels.reshape(-1).copy()
        flat[: bits.size] = _set_lsb(flat[: bits.size], bits)
        return flat.reshape(pixels.shape)

    def extract_bits(self, pixels: Carrier, n_bits: int, key: bytes | None = None) -> Bits:
        self._check_capacity(pixels, n_bits)
        return (pixels.reshape(-1)[:n_bits] & 1).astype(np.uint8)


class RandomSampleLSB(CarrierAlgorithm):
    id: ClassVar[str] = "audio.wav.lsb.random.v1"
    code: ClassVar[int] = 33
    media: ClassVar[str] = "audio"
    domain: ClassVar[str] = "time"
    keyed: ClassVar[bool] = True
    name: ClassVar[str] = "Keyed sample LSB"
    summary: ClassVar[str] = (
        "Sample LSB at positions chosen by a password-keyed permutation, spreading changes over "
        "the whole recording instead of the first seconds."
    )

    def capacity_bits(self, pixels: Carrier) -> int:
        return int(pixels.size) if pixels.size > PUBLIC_PREFIX_SLOTS else 0

    def _positions(self, pixels: Carrier, n: int, key: bytes | None
                   ) -> Iterator[npt.NDArray[np.int64]]:
        if n <= PUBLIC_PREFIX_SLOTS:
            yield np.arange(n, dtype=np.int64)
            return
        yield from keyed_positions(int(pixels.size), n, self._require_key(key), PUBLIC_PREFIX_SLOTS)

    def embed_bits(self, pixels: Carrier, bits: Bits, key: bytes | None = None) -> Carrier:
        self._check_capacity(pixels, bits.size)
        flat = pixels.reshape(-1).copy()
        start = 0
        for pos in self._positions(pixels, bits.size, key):
            flat[pos] = _set_lsb(flat[pos], bits[start:start + pos.size])
            start += pos.size
        return flat.reshape(pixels.shape)

    def extract_bits(self, pixels: Carrier, n_bits: int, key: bytes | None = None) -> Bits:
        self._check_capacity(pixels, n_bits)
        flat = pixels.reshape(-1)
        parts = [(flat[pos] & 1).astype(np.uint8) for pos in self._positions(pixels, n_bits, key)]
        return np.concatenate(parts) if parts else np.zeros(0, np.uint8)


register(SequentialSampleLSB())
register(RandomSampleLSB())
