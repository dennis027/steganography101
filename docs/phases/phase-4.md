# Phase 4 Report: Advanced Image Algorithms & Comparison

**Status:** Complete · 2026-12-07

## Implemented
| Algorithm | Id (code) | Notes |
|---|---|---|
| Pseudorandom LSB | `image.lsb.random.v1` (2) | Keyed Feistel slot permutation; 512-slot public prefix |
| LSB matching (±1) | `image.lsb.matching.v1` (3) | Keyed positions; random ±1; avoids the pairs-of-values artefact |
| 2-bit / 3-bit LSB with OPAP | `image.lsb.k2.v1` (4), `image.lsb.k3.v1` (5) | Error bounded by 2^(k−1) |
| Edge-adaptive LSB | `image.lsb.adaptive.v1` (6) | Texture mask from the 7 MSBs, so no side information is needed |
| DCT mid-band QIM | `image.dct.qim.v1` (7) | 8×8 DCT, 4 coefficients, Δ = 16 |
| Haar DWT detail-band QIM | `image.dwt.haar.qim.v1` (8) | One-level Haar, LH/HL, Δ = 6 |

Also:
* **Comparison engine** (`umbra.benchmark`): every run is embed → extract → SHA-256 check; status
  `ok | does_not_fit | requires_password | failed`. Detectability is `null` until Phase 6.
* `umbra compare` CLI; `POST /api/v1/stego/image/compare` (Operator; synchronous by ADR-003; cover ≤ 4 MP,
  payload ≤ 256 KiB; recorded as a COMPARE operation; audited as `stego.compare`). Responses include amplified,
  max-pooled difference-map previews, which are not persisted.
* Web: **Algorithm Comparison** dashboard (table with magnitude bars, verified badges, difference-map gallery);
  the embed page groups algorithms by domain and enforces a password for keyed algorithms.
* `/algorithms` lists planned algorithms (audio Phase 5, ECC Phase 8, video Phase 9) with `status: planned`.
* New error `EMBEDDING_FAILED` (422) for transform embeddings that cannot be stabilised.

## Architecture changes
* `ImageAlgorithm.extraction_family`: algorithms with identical extractors (random LSB and matching) are tried
  once in stealth extraction and reported by family.
* Keyed algorithms: a body CRC failure is reported as `AUTHENTICATION_FAILED`, because a wrong password and
  corruption cannot be distinguished when positions depend on the key.
* `block_qim.BlockQIM`: shared block-transform QIM with iterative rounding correction (changed blocks only) and
  range-compression fallback; transforms via `tensordot` (6× faster than batched matmul for 2×2 blocks).

## Files
Engine: `image/algorithms/{permutation,lsb_random,lsb_kbit,lsb_adaptive,block_qim}.py`, `benchmark.py`,
`cli.py`, `pipeline.py`, `core/errors.py`, `image/algorithms/{base,__init__}.py`.
Backend: `apps/operations/{views,serializers,urls}.py`, `services/image_stego.py`, `apps/common/errors.py`,
`apps/audit/services.py`, `config/settings/base.py`, `pytest.ini`.
Frontend: `features/stego-image/{compare,compare-util,algorithm-groups,embed}.ts`, `core/{models,api.service,modules}.ts`,
`app.routes.ts`. E2E: `e2e/phase4_test.py`. Docs: `docs/algorithms/{lsb-random,lsb-kbit-adaptive,transform-qim}.md`.

## Tests & results
| Suite | Result |
|---|---|
| Engine | **231 passed** (+ 2 robustness, run with `-m robustness`) · 92 % coverage · ruff + mypy --strict clean |
| Backend | **109 passed** · 92 % coverage (8 algorithms × API embed/extract, compare, authz matrix 9 endpoints × 6 roles) |
| Frontend (Vitest) | **14 passed**; production build clean |
| E2E | Phase 3.5 slice **PASSED** (regression); Phase 4 **PASSED** (keyed embed locks encryption; 8/8 verified comparisons, 8 difference maps) |

Notable tests:
* Feistel bijectivity for domains 1…4097, prefix consistency, public prefix identity, scattering (> 90 % of rows touched).
* Matching vs replacement on a geometric histogram: pair imbalance stays > 0.05 with matching, < 0.015 with replacement.
* Every algorithm × {plain marked, encrypted marked, stealth} with auto-detection and wrong-password checks.
* Advertised `usable_bytes` can actually be filled, for every algorithm.
* QIM: saturated covers (all 0 / all 255), remainder pixels untouched, BER < 0.5 % under sparse ±1 noise
  (sequential LSB ≈ 5 %), and `EMBEDDING_FAILED` path.
* Golden vectors: Feistel output, integer-algorithm stego hashes, stored QIM stego PNGs that must decode.

## Defects found during the phase
1. A keyed wrong password surfaced as `PAYLOAD_CORRUPT`, which is misleading; now `AUTHENTICATION_FAILED`.
2. Test isolation: `docker compose exec api pytest` ran with **dev** settings, because the container's
   `DJANGO_SETTINGS_MODULE` overrode `pytest.ini`. Throttle state leaked between runs and test blobs were
   written to the dev store. Fixed with `--ds=config.settings.test` in addopts, plus a guard test.
   `make test-backend` was unaffected. Orphan test blobs may remain in the dev store volume (harmless;
   content-addressed; the Phase 12 sweeper will remove unreferenced blobs).
3. The first version of a statistical test was wrong (on an even-only cover, matching also equalises pairs);
   it was rewritten with a geometric histogram.

## Measured (synthetic 512×512 RGB)
See the algorithm notes. Summary: LSB family 51.1 dB at full capacity; 2-bit 46.4 dB; 3-bit 40.7 dB;
DCT 46.6 dB at 6 KB capacity; Haar 46.0 dB at 48 KB. Keyed LSB: about 0.26 µs per slot.

## Limitations
* QIM robustness to JPEG, scaling and cropping is **not claimed**; it will be measured with ECC in Phase 8.
* Haar QIM on saturated regions uses range compression (up to about ±18 change, lower PSNR); this is visible in the
  comparison dashboard.
* Adaptive LSB's threshold is fixed (6); on noisy covers it is nearly equivalent to sequential LSB.
* The Feistel round function is a statistical mixer, not a cryptographic PRF; it is used only for scattering.
* Comparison runs synchronously (≤ 4 MP) because passwords must not reach the broker (ADR-003).
* No CSP yet (Phase 12). Previews use `data:` URIs, so `img-src` must allow `data:`.

## Outstanding
* Detectability columns (Phase 6).
* Keyed variants of adaptive / QIM (would need key-independent public prefixes per domain).

## Recommended next phase
Phase 5, audio WAV LSB: reuses the bit-slot interface and the container. Phase 6 steganalysis can then score
every image algorithm in the comparison dashboard.
