# Pseudorandom LSB and LSB matching

| | `image.lsb.random.v1` (code 2) | `image.lsb.matching.v1` (code 3) |
|---|---|---|
| Domain | spatial | spatial |
| Keyed | yes (password required) | yes (password required) |
| Capacity | 1 bit per colour-channel value | same |
| Change per value | LSB replaced (±1) | ±1 at random sign |
| Extractor | read LSB at keyed positions | **identical** (same extraction family) |

## Slot order
Slots 0–511 are the first 512 channel values in raster order (the **public prefix**: it carries the
container preamble, including the KDF salt, so it must be readable before the key exists).
Slot *i* ≥ 512 maps to position `512 + π(i − 512)`, where π is a keyed permutation of
`[0, N − 512)` and N is the number of channel values.

π is a balanced 8-round Feistel network over the smallest even bit-width that covers the domain,
restricted to the domain by **cycle-walking**. Round keys are `HMAC-SHA256(perm_key, "umbra/feistel/v1" ‖ N ‖ r)`,
and `perm_key` comes from HKDF over the Argon2id master key (see crypto-design.md). The round function is a
splitmix64-style mixer.

Why a Feistel PRP rather than shuffling an index array:
* **Prefix consistency**: π(i) depends only on i, so the header can be read before the length is known.
* **Memory**: O(k) for k payload bits, computed in 1 M-element chunks. A full shuffle of a 25 MP image would
  need 600 MB of int64 indices.
* **Determinism across platforms**: pure integer arithmetic (pinned by a golden vector).

**The permutation is not a confidentiality mechanism.** It scatters changes; AES-256-GCM provides secrecy.

## LSB matching (±1 embedding)
When a value's LSB already equals the bit, nothing changes. Otherwise the value is moved by +1 or −1
(0 → +1 and 255 → −1). Both moves flip the LSB, so extraction is unchanged. Replacement only ever moves
2k ↔ 2k+1, which equalises the histogram pairs (2k, 2k+1); that pairs-of-values artefact is what
chi-square, RS and SPA detect. Matching does not create it: `test_matching_avoids_pairs_of_values_artefact`
shows pair imbalance 0.07 → < 0.015 after replacement, but still > 0.05 after matching.
Matching is still detectable by other means (histogram smoothing, calibrated or ML detectors, Phase 6–7).

Without a header (stealth profile) random LSB and matching cannot be told apart, so extraction reports the
extraction family (`image.lsb.random.v1`).

## Wrong password vs corruption
With keyed positions, a wrong password reads the wrong slots, so the body CRC fails. Corruption also fails
the CRC. For keyed algorithms both cases are reported as `AUTHENTICATION_FAILED` ("wrong password or tampered
payload"), because the engine cannot distinguish them.

## Measured (synthetic 512×512 cover, `natural_like(seed=42)`)
Same distortion as sequential LSB: 61.2 dB at 10 % of capacity, 51.1 dB at 100 %, SSIM 0.998.
Speed after in-place optimisation: about 0.26 µs per slot (12 M slots: 3.2 s embed, 2.8 s extract on 8 cores).

## Detectability (expected; measured in Phase 6)
* Random LSB defeats visual LSB-plane inspection and sequential chi-square (changes are not clustered),
  but **not** whole-image RS/SPA.
* Matching additionally removes the pairs-of-values signature.
