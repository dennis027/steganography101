# Transform-domain QIM: DCT and Haar DWT

| | `image.dct.qim.v1` (code 7) | `image.dwt.haar.qim.v1` (code 8) |
|---|---|---|
| Transform | orthonormal 8×8 DCT-II per channel | one-level orthonormal Haar (2×2 blocks) per channel |
| Coefficients | (1,2), (2,1), (2,2), (3,1), mid-band | (0,1) horizontal and (1,0) vertical detail |
| Step Δ | 16 | 6 |
| Capacity | 4 bits / 64 values = 0.0625 bpc | 2 bits / 4 values = 0.5 bpc |

A one-level 2-D Haar DWT on non-overlapping 2×2 blocks is exactly `H·X·Hᵀ` with `H = [[1,1],[1,−1]]/√2`,
so both algorithms share one block-transform QIM implementation (`block_qim.py`). The DCT matrix is checked
against `scipy.fft.dctn(norm="ortho")`.

## Dither-modulation QIM
    embed:   c' = Δ·round((c − b·Δ/2)/Δ) + b·Δ/2
    extract: b  = round(c / (Δ/2)) mod 2
Each decision has a margin of Δ/4 (DCT: 4, Haar: 1.5) against later perturbation.

## Integer output: iterative correction
Pixels are rounded and clipped back to uint8, which perturbs coefficients (in an orthonormal basis, rounding
error adds about σ = 0.29 per coefficient). Embedding therefore:
1. quantises all target coefficients, inverse-transforms, rounds and clips;
2. re-transforms **only the blocks changed in the previous pass** and re-quantises wrong coefficients
   (up to 12 passes);
3. if blocks still fail (typically saturated ones, where clipping fights the change), compresses their dynamic
   range into [16, 239] and retries;
4. if a bit still cannot be placed, raises `EMBEDDING_FAILED`. It never writes an unreadable image.

Step 3 is a visible trade-off: on saturated regions the Haar method can change values by up to about ±18 and
PSNR drops (36.7 dB on a synthetic black/white cover). The comparison dashboard shows this per image.

## Ordering and prefix consistency
Slots run block-row, block-column, channel, coefficient. Extraction of *n* bits transforms only the block rows it
needs. Remainder rows and columns (dimensions not divisible by the block size) are never touched (tested).
Processing is in strips of 64 block rows to bound memory.

## Measured
| | DCT QIM | Haar QIM |
|---|---|---|
| 512×512 synthetic: capacity | 6,144 B | 49,152 B |
| PSNR @ 10 % / 100 % | 56.6 / 46.6 dB | 55.9 / 46.0 dB |
| SSIM @ 100 % | 0.9943 | 0.9936 |
| 4 MP, full capacity: embed / extract | ≈ 2–2.7 s / 0.6 s | ≈ 2.5 s / 0.2 s |
| Sparse ±1 noise on 10 % of values: bit error rate | < 0.5 % (tested) | < 0.5 % (tested) |
| Same noise on sequential LSB | ≈ 5 % | |

## Robustness: what is and is not claimed
Output is PNG. QIM tolerates small perturbations, but **no claim is made about JPEG recompression, scaling or
cropping** until the Phase 8 robustness matrix measures them with error correction. Without ECC, a single wrong
bit fails the CRC and the payload is lost, as with every algorithm here.

## Floating-point determinism
Rounding of `.5` cases can differ between BLAS builds, so the golden test for QIM pins **decoding** of stored
stego PNGs (`tests/golden/*_qim_v1.png`) rather than byte-exact embedding output.
