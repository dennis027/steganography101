"""Image embedding algorithms and their registry."""

from __future__ import annotations

from ...core.errors import InvalidParameter
from .base import ImageAlgorithm
from .block_qim import DctQIM, HaarQIM
from .lsb_adaptive import AdaptiveLSB
from .lsb_kbit import ThreeBitLSB, TwoBitLSB
from .lsb_random import MatchingLSB, RandomLSB
from .lsb_sequential import SequentialLSB

_ALGORITHMS: dict[str, ImageAlgorithm] = {}


def register(algo: ImageAlgorithm) -> None:
    if algo.id in _ALGORITHMS or any(a.code == algo.code for a in _ALGORITHMS.values()):
        raise ValueError(f"duplicate algorithm registration: {algo.id}")
    _ALGORITHMS[algo.id] = algo


def get_algorithm(algorithm_id: str) -> ImageAlgorithm:
    try:
        return _ALGORITHMS[algorithm_id]
    except KeyError:
        raise InvalidParameter("Unknown algorithm", algorithm=algorithm_id) from None


def get_algorithm_by_code(code: int) -> ImageAlgorithm | None:
    return next((a for a in _ALGORITHMS.values() if a.code == code), None)


def list_algorithms() -> list[ImageAlgorithm]:
    return sorted(_ALGORITHMS.values(), key=lambda a: a.code)


register(SequentialLSB())
register(RandomLSB())
register(MatchingLSB())
register(TwoBitLSB())
register(ThreeBitLSB())
register(AdaptiveLSB())
register(DctQIM())
register(HaarQIM())

__all__ = ["ImageAlgorithm", "get_algorithm", "get_algorithm_by_code", "list_algorithms"]
