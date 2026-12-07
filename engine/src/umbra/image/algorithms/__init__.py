"""Image embedding algorithms and their registry."""

from __future__ import annotations

from ...core.registry import get_algorithm, get_algorithm_by_code, list_algorithms, register
from .base import ImageAlgorithm
from .block_qim import DctQIM, HaarQIM, LumaDctQIM
from .lsb_adaptive import AdaptiveLSB
from .lsb_kbit import ThreeBitLSB, TwoBitLSB
from .lsb_random import MatchingLSB, RandomLSB
from .lsb_sequential import SequentialLSB

register(SequentialLSB())
register(RandomLSB())
register(MatchingLSB())
register(TwoBitLSB())
register(ThreeBitLSB())
register(AdaptiveLSB())
register(DctQIM())
register(HaarQIM())
register(LumaDctQIM())

__all__ = ["ImageAlgorithm", "get_algorithm", "get_algorithm_by_code", "list_algorithms"]
