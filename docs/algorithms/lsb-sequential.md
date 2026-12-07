# Sequential LSB replacement (`image.lsb.sequential.v1`, code 1)

## Mathematical principle
For each 8-bit carrier value `v` and message bit `m ∈ {0,1}`:

```
v' = (v AND 0xFE) OR m
```

so `|v' − v| ≤ 1`. With a uniformly random bitstream (always the case once
encryption is on), half of the used values change. At rate `r` bits per
channel, the expected MSE is `r/2` and

```
PSNR = 10·log10(255² / (r/2))   →   ≈ 51.14 dB at r = 1
```

## Slots and capacity
- Carrier: colour channels R, G, B (or L for grayscale); **alpha is never used**.
- Canonical slot order: row-major, then channel: `(0,0,R), (0,0,G), (0,0,B), (0,1,R), …`.
- Capacity: `H × W × C` bits. Usable bytes = `floor(H·W·C / 8)` minus the
  container preamble (24 B plain, 58 B + 16 B tag encrypted) minus inner
  metadata (55 B for text, + filename/MIME for files).

## Embedding
1. Build the container frame (spec 04).
2. Convert to bits MSB-first.
3. Write bit *i* into the LSB of slot *i*. Slots after the frame are untouched.

## Extraction
1. Read the first 20 bytes (160 slots) and parse/verify the fixed header (magic, CRC).
2. Read the preamble + `body_len` bytes; verify the body CRC.
3. Decode the inner payload; verify SHA-256 of the recovered data.

## Visual distortion
Invisible to humans (≤ 1 grey level). Measured PSNR at full capacity in tests:
≈ 51.1 dB (`test_full_capacity_psnr_matches_theory`).

## Computational cost
O(n) vectorised NumPy over the used slots. Under 100 ms for a 12 MP image on the
dev machine (benchmarked in Phase 12).

## Robustness
**None.** Any lossy compression, resize, crop that removes the top rows,
colour conversion or filtering destroys the payload. A crop that keeps the top
rows and full width preserves it.

## Known limitations / detectability
- **LSB replacement asymmetry:** even values only increase and odd values only
  decrease, which equalises pairs-of-values histograms. The chi-square attack
  (Westfeld & Pfitzmann 1999) detects it with near certainty at moderate rates.
- **Sequential placement:** changes are concentrated at the top of the image.
  The sequential chi-square curve *locates* and sizes the payload, and the
  LSB-plane visual attack shows a noise band.
- The `marked` profile header (`UMBR`) is a deterministic signature. Use the
  `stealth` profile (Phase 2) to avoid it.

This algorithm exists as the baseline and as a known-positive target for
steganalysis (Phase 6). It is not a secure steganographic method.
