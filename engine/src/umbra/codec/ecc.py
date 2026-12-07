"""Reed–Solomon error correction with byte interleaving (container v2, Phase 8).

* Codewords are RS over GF(2⁸) (``reedsolo``), ``nsym`` parity bytes per codeword
  of at most 255 bytes, so each corrects up to ``nsym // 2`` byte errors.
* The message is split into chunks of ``255 − nsym`` bytes; the last chunk is
  shortened. Codewords are **byte-interleaved** (byte 0 of every codeword, then
  byte 1, …), so a burst of damaged carrier positions — a JPEG block, a scratch —
  is spread over many codewords instead of overwhelming one.
* :func:`decode` reports how many bytes were corrected; a codeword with too many
  errors raises :class:`PayloadCorrupt` (never silently wrong data: the caller
  still checks the body CRC and, when encrypted, the GCM tag).
"""

from __future__ import annotations

from dataclasses import dataclass

from reedsolo import ReedSolomonError, RSCodec

from ..core.errors import InvalidParameter, PayloadCorrupt

MAX_CODEWORD = 255
LEVELS: dict[str, int] = {"none": 0, "low": 16, "medium": 32, "high": 64}


def nsym_for(level: str | int | None) -> int:
    if level is None:
        return 0
    if isinstance(level, int):
        if level not in LEVELS.values():
            raise InvalidParameter("Unsupported ECC strength", nsym=level)
        return level
    if level not in LEVELS:
        raise InvalidParameter("Unknown ECC level", level=level)
    return LEVELS[level]


def _codec(nsym: int) -> RSCodec:
    return RSCodec(nsym, nsize=MAX_CODEWORD)


def codeword_lengths(message_len: int, nsym: int) -> list[int]:
    k = MAX_CODEWORD - nsym
    full, rest = divmod(message_len, k)
    return [MAX_CODEWORD] * full + ([rest + nsym] if rest else [])


def encoded_length(message_len: int, nsym: int) -> int:
    return sum(codeword_lengths(message_len, nsym))


def interleave(codewords: list[bytes]) -> bytes:
    out = bytearray()
    longest = max((len(cw) for cw in codewords), default=0)
    for i in range(longest):
        for cw in codewords:
            if i < len(cw):
                out.append(cw[i])
    return bytes(out)


def deinterleave(data: bytes, lengths: list[int]) -> list[bytearray]:
    cws = [bytearray() for _ in lengths]
    pos = 0
    for i in range(max(lengths, default=0)):
        for j, n in enumerate(lengths):
            if i < n:
                cws[j].append(data[pos])
                pos += 1
    return cws


def encode(message: bytes, nsym: int) -> bytes:
    if nsym == 0:
        return message
    k = MAX_CODEWORD - nsym
    rs = _codec(nsym)
    cws = [bytes(rs.encode(message[i:i + k])) for i in range(0, len(message), k)]
    return interleave(cws)


@dataclass(frozen=True)
class Decoded:
    message: bytes
    corrected_bytes: int


def decode(data: bytes, message_len: int, nsym: int) -> Decoded:
    if nsym == 0:
        return Decoded(data[:message_len], 0)
    lengths = codeword_lengths(message_len, nsym)
    if len(data) < sum(lengths):
        raise PayloadCorrupt("Error-corrected body is truncated")
    rs = _codec(nsym)
    out = bytearray()
    fixed = 0
    for cw in deinterleave(data, lengths):
        try:
            msg, _, errata = rs.decode(cw)
        except ReedSolomonError:
            raise PayloadCorrupt("Too many errors for the error-correcting code") from None
        out += msg
        fixed += len(errata)
    return Decoded(bytes(out), fixed)
