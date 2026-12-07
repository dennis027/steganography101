"""Text embedding algorithm: zero-width characters (code 96; the text range is 96–127)."""

from __future__ import annotations

from typing import ClassVar

from ..audio.algorithms import SequentialSampleLSB
from ..core.registry import register


class ZeroWidthText(SequentialSampleLSB):
    id: ClassVar[str] = "text.zerowidth.v1"
    code: ClassVar[int] = 96
    media: ClassVar[str] = "text"
    domain: ClassVar[str] = "unicode"
    name: ClassVar[str] = "Zero-width characters"
    summary: ClassVar[str] = (
        "Writes the payload as invisible zero-width Unicode characters (2 bits each) inside "
        "ordinary text. The visible text is unchanged. Survives copy and paste where zero-width "
        "characters are preserved; trivially found by anyone who looks for them."
    )


register(ZeroWidthText())
