"""Transform-domain embedding by quantisation index modulation (QIM).

Each colour channel is split into non-overlapping ``B×B`` blocks; each block is
transformed with an orthonormal basis ``D`` (``C = D·X·Dᵀ``) and selected
coefficients carry one bit each by dither modulation:

    embed:   c' = Δ·round((c − b·Δ/2) / Δ) + b·Δ/2
    extract: b  = round(c / (Δ/2)) mod 2

Slot order: block rows, block columns, channel, coefficient, which is prefix-consistent.

Because pixels must be rounded to integers and clipped to [0, 255], a
coefficient can land on the wrong side of a decision boundary. Embedding
therefore re-transforms and re-quantises the wrong coefficients until every
bit reads back correctly. Blocks that still fail (typically saturated ones,
where clipping fights the change) have their dynamic range compressed into
[16, 239] and are retried. If a bit still cannot be placed, embedding fails
loudly rather than producing an unreadable image.

The output must be stored losslessly (PNG). QIM tolerates small perturbations
(up to Δ/4 per coefficient), but the robustness to JPEG and other attacks is
**measured** in the Phase 8 robustness matrix, not claimed here.
See docs/algorithms/transform-qim.md.
"""

from __future__ import annotations

import math
from typing import ClassVar

import numpy as np
import numpy.typing as npt

from ...core.errors import CapacityExceeded, EmbeddingFailed
from .base import Bits, ImageAlgorithm, Pixels

F64 = npt.NDArray[np.float64]
MAX_ITERS = 12
STRIP_BLOCK_ROWS = 64


def dct_matrix(n: int) -> F64:
    k = np.arange(n)[:, None]
    i = np.arange(n)[None, :]
    d = np.sqrt(2.0 / n) * np.cos(np.pi * (2 * i + 1) * k / (2 * n))
    d[0] /= np.sqrt(2.0)
    out: F64 = d.astype(np.float64)
    return out


HAAR2: F64 = np.array([[1.0, 1.0], [1.0, -1.0]]) / np.sqrt(2.0)


class BlockQIM(ImageAlgorithm):
    block: ClassVar[int]
    basis: ClassVar[F64]
    coefficients: ClassVar[tuple[tuple[int, int], ...]]
    delta: ClassVar[float]

    # -- geometry ---------------------------------------------------------------------------
    def _grid(self, pixels: Pixels) -> tuple[int, int, int]:
        b = self.block
        return pixels.shape[0] // b, pixels.shape[1] // b, pixels.shape[2]

    def _per_row(self, pixels: Pixels) -> int:
        _, nbx, ch = self._grid(pixels)
        return nbx * ch * len(self.coefficients)

    def capacity_bits(self, pixels: Pixels) -> int:
        nby, nbx, ch = self._grid(pixels)
        return nby * nbx * ch * len(self.coefficients)

    def _to_blocks(self, strip: F64) -> F64:
        """(rows·B, nbx·B, C) → (rows, nbx, C, B, B)."""
        b = self.block
        r, w, c = strip.shape[0] // b, strip.shape[1] // b, strip.shape[2]
        return strip.reshape(r, b, w, b, c).transpose(0, 2, 4, 1, 3)

    def _from_blocks(self, blocks: F64) -> F64:
        r, w, c, b, _ = blocks.shape
        return blocks.transpose(0, 3, 1, 4, 2).reshape(r * b, w * b, c)

    @staticmethod
    def _sandwich(blocks: F64, left: F64, right: F64) -> F64:
        """``left · X · right`` for every block, as two large BLAS contractions."""
        t = np.tensordot(blocks, right, axes=([-1], [0]))      # X·R      (..., j, l)
        t = np.tensordot(t, left, axes=([-2], [1]))            # (..., l, i)
        return np.swapaxes(t, -1, -2)

    def _coefs(self, blocks: F64) -> F64:
        return self._sandwich(blocks, self.basis, self.basis.T)

    def _inverse(self, coefs: F64) -> F64:
        return self._sandwich(coefs, self.basis.T, self.basis)

    def _select(self, coefs: F64) -> F64:
        """(rows, nbx, C, B, B) → flat slot-ordered coefficient values."""
        ii = [p[0] for p in self.coefficients]
        jj = [p[1] for p in self.coefficients]
        return coefs[..., ii, jj].reshape(-1)

    # -- QIM --------------------------------------------------------------------------------
    def _decode(self, c: F64) -> Bits:
        return (np.rint(c / (self.delta / 2)).astype(np.int64) & 1).astype(np.uint8)

    def _quantise(self, c: F64, bits: Bits) -> F64:
        off = bits.astype(np.float64) * (self.delta / 2)
        out: F64 = np.rint((c - off) / self.delta) * self.delta + off
        return out

    # -- embedding --------------------------------------------------------------------------
    def _embed_strip(self, strip: Pixels, bits: Bits) -> Pixels:
        """Embed ``bits`` (a prefix of this strip's slots) into an integer strip."""
        n = bits.size
        ii = np.array([p[0] for p in self.coefficients])
        jj = np.array([p[1] for p in self.coefficients])
        n_coef = len(self.coefficients)
        x = strip.astype(np.float64)
        work = self._to_blocks(x).copy()
        shape = work.shape
        flat_blocks = work.reshape(-1, self.block, self.block)
        n_units = math.ceil(n / n_coef)
        flat_bits = np.zeros(n_units * n_coef, np.uint8)
        flat_bits[:n] = bits
        flat_active = np.zeros(n_units * n_coef, bool)
        flat_active[:n] = True
        unit_bits = flat_bits.reshape(n_units, n_coef)
        active = flat_active.reshape(n_units, n_coef)

        target = flat_blocks[:n_units]
        # Only blocks modified in the previous pass can change, so later passes re-check
        # just those. The first pass quantises every active coefficient.
        idx = np.arange(n_units)
        first = True
        for attempt in range(2):
            for _ in range(MAX_ITERS + 1):
                coefs = self._coefs(target[idx])
                cur = coefs[:, ii, jj]
                fix = active[idx] if first else (
                    (self._decode(cur) != unit_bits[idx]) & active[idx])
                rows = fix.any(axis=1)
                if not first and not rows.any():
                    break
                first = False
                q = self._quantise(cur, unit_bits[idx])
                coefs[:, ii, jj] = np.where(fix, q, cur)
                target[idx[rows]] = np.clip(np.rint(self._inverse(coefs[rows])), 0, 255)
                idx = idx[rows]
            else:
                if attempt == 0:
                    # Compress the dynamic range of still-failing blocks away from 0/255, retry.
                    target[idx] = np.rint(16 + target[idx] * (223 / 255))
                    first = True
                    continue
                raise EmbeddingFailed(failing_blocks=int(idx.size))
            break
        flat_blocks[:n_units] = target
        return self._from_blocks(flat_blocks.reshape(shape)).astype(np.uint8)

    def embed_bits(self, pixels: Pixels, bits: Bits, key: bytes | None = None) -> Pixels:
        self._check_capacity(pixels, bits.size)
        out = pixels.copy()
        b = self.block
        _, nbx, _ = self._grid(pixels)
        per_row = self._per_row(pixels)
        bits = bits.astype(np.uint8, copy=False)
        rows_needed = math.ceil(bits.size / per_row) if per_row else 0
        for r0 in range(0, rows_needed, STRIP_BLOCK_ROWS):
            r1 = min(r0 + STRIP_BLOCK_ROWS, rows_needed)
            chunk = bits[r0 * per_row: r1 * per_row]
            region = out[r0 * b: r1 * b, : nbx * b]
            out[r0 * b: r1 * b, : nbx * b] = self._embed_strip(region, chunk)
        return out

    def extract_bits(self, pixels: Pixels, n_bits: int, key: bytes | None = None) -> Bits:
        if n_bits > self.capacity_bits(pixels):
            raise CapacityExceeded(needed_bits=int(n_bits),
                                   capacity_bits=self.capacity_bits(pixels))
        b = self.block
        _, nbx, _ = self._grid(pixels)
        per_row = self._per_row(pixels)
        rows_needed = math.ceil(n_bits / per_row) if per_row else 0
        parts: list[Bits] = []
        for r0 in range(0, rows_needed, STRIP_BLOCK_ROWS):
            r1 = min(r0 + STRIP_BLOCK_ROWS, rows_needed)
            region = pixels[r0 * b: r1 * b, : nbx * b].astype(np.float64)
            parts.append(self._decode(self._select(self._coefs(self._to_blocks(region)))))
        if not parts:
            return np.zeros(0, np.uint8)
        return np.concatenate(parts)[:n_bits]


class DctQIM(BlockQIM):
    id: ClassVar[str] = "image.dct.qim.v1"
    code: ClassVar[int] = 7
    name: ClassVar[str] = "DCT mid-band QIM"
    summary: ClassVar[str] = (
        "Quantisation index modulation of four mid-frequency coefficients in each 8×8 DCT block "
        "(per channel). Low capacity (1/16 bit per channel value); tolerates small perturbations."
    )
    domain: ClassVar[str] = "dct"
    block: ClassVar[int] = 8
    basis: ClassVar[F64] = dct_matrix(8)
    coefficients: ClassVar[tuple[tuple[int, int], ...]] = ((1, 2), (2, 1), (2, 2), (3, 1))
    delta: ClassVar[float] = 16.0


class HaarQIM(BlockQIM):
    id: ClassVar[str] = "image.dwt.haar.qim.v1"
    code: ClassVar[int] = 8
    name: ClassVar[str] = "DWT (Haar) detail-band QIM"
    summary: ClassVar[str] = (
        "Quantisation index modulation of the horizontal and vertical detail coefficients of a "
        "one-level Haar wavelet transform. Half a bit per channel value."
    )
    domain: ClassVar[str] = "dwt"
    block: ClassVar[int] = 2
    basis: ClassVar[F64] = HAAR2
    coefficients: ClassVar[tuple[tuple[int, int], ...]] = ((0, 1), (1, 0))
    delta: ClassVar[float] = 6.0


# ITU-R BT.601 luma weights, as used by JPEG's RGB → YCbCr conversion.
LUMA = np.array([0.299, 0.587, 0.114])


def luma(pixels: Pixels) -> F64:
    x = pixels.astype(np.float64)
    out: F64 = x[..., 0] if x.shape[2] == 1 else x[..., :3] @ LUMA
    return out


class LumaDctQIM(BlockQIM):
    """QIM on the luminance plane, for robustness to JPEG.

    JPEG converts RGB to YCbCr and subsamples chroma, so bits embedded in R, G and B
    independently are destroyed by mild compression; luminance survives. The luma
    change ΔY is added equally to R, G and B (the BT.601 weights sum to 1), so luma
    moves by exactly the integer ΔY and chroma is nearly untouched. Low-frequency
    coefficients and a large step (Δ = 32) trade capacity and some distortion for
    robustness; the robustness matrix measures what that buys.
    """

    id: ClassVar[str] = "image.dct.luma.qim.v1"
    code: ClassVar[int] = 9
    name: ClassVar[str] = "Robust luma DCT QIM"
    summary: ClassVar[str] = (
        "QIM of three low-frequency coefficients per 8×8 block of the luminance plane, with a "
        "large step. Very low capacity (3 bits per 64 pixels) but designed to survive "
        "moderate JPEG compression together with error correction."
    )
    domain: ClassVar[str] = "dct"
    block: ClassVar[int] = 8
    basis: ClassVar[F64] = dct_matrix(8)
    coefficients: ClassVar[tuple[tuple[int, int], ...]] = ((0, 1), (1, 0), (1, 1))
    delta: ClassVar[float] = 32.0

    def _grid(self, pixels: Pixels) -> tuple[int, int, int]:
        return pixels.shape[0] // 8, pixels.shape[1] // 8, 1

    def _slots(self, y: F64) -> tuple[F64, F64]:
        coefs = self._coefs(self._to_blocks(y[:, :, None]))
        ii = [p[0] for p in self.coefficients]
        jj = [p[1] for p in self.coefficients]
        return coefs, coefs[..., ii, jj].reshape(-1)

    def embed_bits(self, pixels: Pixels, bits: Bits, key: bytes | None = None) -> Pixels:
        self._check_capacity(pixels, bits.size)
        n = bits.size
        nby, nbx, _ = self._grid(pixels)
        h, w = nby * 8, nbx * 8
        out = pixels.astype(np.int16)
        ii = [p[0] for p in self.coefficients]
        jj = [p[1] for p in self.coefficients]
        ch = slice(0, min(3, pixels.shape[2]))
        for attempt in range(2):
            first = True
            for _ in range(MAX_ITERS + 1):
                y = luma(out[:h, :w].astype(np.uint8))
                coefs, flat = self._slots(y)
                cur = flat[:n]
                fix = np.ones(n, bool) if first else self._decode(cur) != bits
                if not first and not fix.any():
                    return out.astype(np.uint8)
                first = False
                new = flat.copy()
                new[:n] = np.where(fix, self._quantise(cur, bits), cur)
                coefs[..., ii, jj] = new.reshape(coefs[..., ii, jj].shape)
                target = self._from_blocks(self._inverse(coefs))[:, :, 0]
                d = np.rint(target - y).astype(np.int16)
                out[:h, :w, ch] = np.clip(out[:h, :w, ch] + d[:, :, None], 0, 255)
            if attempt == 0:
                # Pull still-failing blocks away from 0/255 so clipping stops fighting, retry.
                wrong = np.zeros(nby * nbx * len(ii), bool)
                now = self._slots(luma(out[:h, :w].astype(np.uint8)))[1][:n]
                wrong[:n] = self._decode(now) != bits
                blocks = wrong.reshape(nby, nbx, len(ii)).any(axis=2)
                mask = np.repeat(np.repeat(blocks, 8, axis=0), 8, axis=1)
                region = out[:h, :w]
                region[mask] = np.rint(16 + region[mask] * (223 / 255)).astype(np.int16)
                continue
        raise EmbeddingFailed()

    def extract_bits(self, pixels: Pixels, n_bits: int, key: bytes | None = None) -> Bits:
        if n_bits > self.capacity_bits(pixels):
            raise CapacityExceeded(needed_bits=int(n_bits),
                                   capacity_bits=self.capacity_bits(pixels))
        nby, nbx, _ = self._grid(pixels)
        y = luma(pixels[: nby * 8, : nbx * 8])
        return self._decode(self._slots(y)[1][:n_bits])
