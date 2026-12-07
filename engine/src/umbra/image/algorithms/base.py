"""Embedding-algorithm interface.

Algorithms deal only in *bits*: framing, compression, encryption and ECC are the
pipeline's job. Every algorithm exposes an ordered sequence of carrier *slots*.
``embed_bits`` writes bit *i* into slot *i*; ``extract_bits(n)`` reads slots
``0..n-1``. Reading a prefix must return the same bits whatever ``n`` is
(prefix consistency), because the pipeline reads the header before it knows the
total length.

Keyed algorithms must keep the first ``PUBLIC_PREFIX_SLOTS`` slots independent
of the key, so the preamble (which carries the KDF salt) can be read before the
key exists (spec §3.6).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import ClassVar

import numpy as np
import numpy.typing as npt

PUBLIC_PREFIX_SLOTS = 512

Pixels = npt.NDArray[np.uint8]
Bits = npt.NDArray[np.uint8]


@dataclass(frozen=True)
class AlgorithmInfo:
    id: str
    code: int
    name: str
    summary: str
    domain: str  # "spatial" | "dct" | "dwt"
    keyed: bool
    requires_password: bool
    lossless_output_required: bool
    status: str = "available"


class ImageAlgorithm(ABC):
    id: ClassVar[str]
    code: ClassVar[int]
    name: ClassVar[str]
    summary: ClassVar[str]
    domain: ClassVar[str] = "spatial"
    keyed: ClassVar[bool] = False
    # Algorithms whose extractors are identical (they differ only in how values are changed)
    # share a family; without a header they cannot be told apart (stealth profile).
    extraction_family: ClassVar[str | None] = None

    @property
    def family(self) -> str:
        return self.extraction_family or self.id

    @property
    def info(self) -> AlgorithmInfo:
        return AlgorithmInfo(self.id, self.code, self.name, self.summary, self.domain,
                             self.keyed, self.keyed, True)

    @abstractmethod
    def capacity_bits(self, pixels: Pixels) -> int:
        """Number of payload bits this cover can carry."""

    @abstractmethod
    def embed_bits(self, pixels: Pixels, bits: Bits, key: bytes | None = None) -> Pixels:
        """Return a new array with ``bits`` embedded (the input is never modified)."""

    @abstractmethod
    def extract_bits(self, pixels: Pixels, n_bits: int, key: bytes | None = None) -> Bits:
        """Read the first ``n_bits`` slots."""

    def _check_capacity(self, pixels: Pixels, n_bits: int) -> None:
        from ...core.errors import CapacityExceeded

        cap = self.capacity_bits(pixels)
        if n_bits > cap:
            raise CapacityExceeded(needed_bits=int(n_bits), capacity_bits=int(cap))

    def _require_key(self, key: bytes | None) -> bytes:
        from ...core.errors import InvalidParameter

        if self.keyed and not key:
            raise InvalidParameter("This algorithm requires a password-derived key")
        return key or b""
