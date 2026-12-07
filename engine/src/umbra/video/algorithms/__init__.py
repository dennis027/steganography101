"""Video embedding algorithms: LSB of RGB values across lossless FFV1 frames.

Slots are the frames' RGB values in storage order (frame, row, column, channel), so the
algorithms are the sample-LSB algorithms applied to a 4-D array:

* ``video.ffv1.lsb.v1`` (code 64): sequential: the payload fills the first frames.
* ``video.ffv1.lsb.random.v1`` (code 65): keyed Feistel permutation over every value of every
  frame, identity on the first ``PUBLIC_PREFIX_SLOTS`` (spec §3.6), so changes are spread
  across the whole clip.

Both need lossless storage: any lossy re-encode destroys LSBs.
See docs/algorithms/video-ffv1-lsb.md.
"""

from __future__ import annotations

from typing import ClassVar

from ...audio.algorithms import RandomSampleLSB, SequentialSampleLSB
from ...core.registry import register


class SequentialFrameLSB(SequentialSampleLSB):
    id: ClassVar[str] = "video.ffv1.lsb.v1"
    code: ClassVar[int] = 64
    media: ClassVar[str] = "video"
    domain: ClassVar[str] = "spatial"
    name: ClassVar[str] = "Frame LSB (FFV1)"
    summary: ClassVar[str] = (
        "Replaces the least significant bit of each RGB value, frame by frame, and writes "
        "lossless FFV1. One bit per value; changes concentrate in the first frames. Destroyed by "
        "any lossy re-encode."
    )


class RandomFrameLSB(RandomSampleLSB):
    id: ClassVar[str] = "video.ffv1.lsb.random.v1"
    code: ClassVar[int] = 65
    media: ClassVar[str] = "video"
    domain: ClassVar[str] = "spatial"
    name: ClassVar[str] = "Keyed frame LSB (FFV1)"
    summary: ClassVar[str] = (
        "Frame LSB at positions chosen by a password-keyed permutation across all frames, so "
        "no single frame carries the payload. Lossless FFV1 output; requires a password."
    )


register(SequentialFrameLSB())
register(RandomFrameLSB())
