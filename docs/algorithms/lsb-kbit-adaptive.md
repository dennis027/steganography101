# k-bit LSB (OPAP) and edge-adaptive LSB

## k-bit LSB: `image.lsb.k2.v1` (code 4), `image.lsb.k3.v1` (code 5)
Each channel value carries *k* bits in its *k* low bits, most significant first.
Slot *i* is bit `k−1−(i mod k)` of channel `i // k`. A partially used final channel keeps its other low bits.

**Optimal pixel adjustment (OPAP; Chan & Cheng, *Pattern Recognition* 37, 2004):** after replacement, if the
error exceeds 2^(k−1) the value is moved by ±2^k when that stays in [0, 255]. The *k* low bits are unchanged,
so extraction is unaffected; the maximum error falls from 2^k − 1 to 2^(k−1) (tested), except next to 0/255
where the move is not possible.

## Edge-adaptive LSB: `image.lsb.adaptive.v1` (code 6)
Only textured positions carry bits. Texture is measured on the **7 most significant bits** (`v = value >> 1`),
which LSB replacement never alters:

    c = |v − v_right| + |v − v_down| + |v − v_left| + |v − v_up|    (per channel, edge-replicated)
    carrier ⇔ c ≥ 6

The extractor recomputes the same mask from the stego image, with no side information (tested:
`carrier_mask(stego) == carrier_mask(cover)`). Capacity depends on the image:

| Synthetic cover (512×512 RGB) | Carrier fraction |
|---|---|
| Very smooth (Gaussian σ = 8, no noise) | 16 % |
| Moderate (σ = 4, noise σ = 2) | 74 % |
| Textured (σ = 2, noise σ = 4) | 97 % |
| `natural_like` test cover (10 % uniform noise) | 98 % |

On noisy covers it behaves like sequential LSB. Its value is on covers with large flat regions, which it leaves
untouched (tested), and where LSB changes are easiest to model statistically. Not keyed: positions are public.

## Measured (synthetic 512×512 cover)
| Algorithm | Capacity | PSNR @ 10 % | PSNR @ 100 % | SSIM @ 100 % | Max Δ |
|---|---|---|---|---|---|
| 2-bit LSB (OPAP) | 196,608 B | 56.4 dB | 46.4 dB | 0.9940 | ±2 |
| 3-bit LSB (OPAP) | 294,912 B | 50.7 dB | 40.7 dB | 0.9784 | ±4 |
| Edge-adaptive LSB | 96,669 B | 61.2 dB | 51.2 dB | 0.9980 | ±1 |
