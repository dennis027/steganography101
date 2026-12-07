# Robust luma DCT QIM (`image.dct.luma.qim.v1`, code 9)

| | |
|---|---|
| Plane | Luminance Y = 0.299 R + 0.587 G + 0.114 B (BT.601) |
| Transform | orthonormal 8×8 DCT-II |
| Coefficients | (0,1), (1,0), (1,1): low frequency |
| Step Δ | 32 (decision margin ±8) |
| Capacity | 3 bits per 64 pixels (≈ 0.047 bpp) |
| Keyed | no (ECC compatible) |

## Why it exists

The Phase 8 robustness matrix showed that `image.dct.qim.v1`, which embeds in R, G and B independently,
fails at JPEG q90 with about 38 % BER. JPEG converts to YCbCr and subsamples chroma 2×2, which mixes the
three channels. Bits embedded in luminance survive.

## Embedding

The algorithm uses the shared block-QIM engine ([transform-qim.md](transform-qim.md)). It computes the
luma plane, quantises the chosen coefficients, inverse-transforms to obtain the luma change ΔY, and then
adds that integer ΔY **equally to R, G and B**. The BT.601 weights sum to 1, so luma moves by exactly ΔY and
chroma is almost unchanged. Iterative correction (re-quantising blocks broken by rounding and clipping) and
the saturation fallback work as for the other QIM methods. Greyscale covers embed directly in the single
channel.

## Trade-offs (measured, 384² natural-like cover, 128-byte probe)

* **PSNR:** 47.8 dB with no ECC and 44.4 dB with RS high. The LSB methods reach 69–75 dB.
* **Survives:** JPEG q95 (4:4:4), q90 and q75; Gaussian noise σ = 1 and 2; brightness +4 (a constant
  shift moves only the DC coefficient, which is not used); downscale to 90 % and back (RS high repaired the
  one remaining byte error).
* **Does not survive:** impulse noise (≈ 14–15 % BER, beyond RS high: a pixel forced to 0 or 255 moves
  every coefficient of its block by up to ±32) and cropping (the 8×8 grid loses synchronisation).
* **Detectability:** the large step leaves a lattice footprint. The Phase 7 QIM-lattice features are
  computed for Δ=16 and Δ=6, not Δ=32, so the model card's figures do not cover this algorithm.

Low capacity is the price of robustness. Covers need roughly 4× the area that DCT mid-band QIM needs for
the same message.
