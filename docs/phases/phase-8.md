# Phase 8 Report: Robustness and Error Correction

**Status:** Complete · 2026-12-07

## Implemented
* **Reed–Solomon ECC** (`umbra.codec.ecc`):
  * Levels `none` / `low` (16 parity bytes) / `medium` (32) / `high` (64) per 255-byte codeword.
  * Byte interleaving across codewords.
  * The number of repaired bytes is reported.
* **Container v2** (`umbra.core.container`):
  * A 240-byte robust preamble: a 56-byte core, RS(80,56), three copies, bitwise majority vote, then RS.
  * The body is RS-protected; when encrypted, the GCM associated data covers every header field.
  * Extraction tries v1 first, then v2. v1 output is unchanged when ECC is not requested.
  * ECC is refused for keyed algorithms and for the stealth profile (see the spec).
* **New algorithm `image.dct.luma.qim.v1`** (code 9):
  * QIM on three low-frequency DCT coefficients of the luminance plane, Δ = 32.
  * Added because the matrix showed that no existing method survives JPEG. See [luma-qim.md](../algorithms/luma-qim.md).
* **Robustness matrix** (`umbra.robustness`):
  * Embeds a random probe with each algorithm × ECC level and applies 10 attacks: none, JPEG 95/90/75,
    Gaussian σ 1/2, impulse 0.5 %, brightness +4, rescale 90 %, crop 8 px.
  * It then performs a **real** extraction. ✓ means the SHA-256 was verified; nothing is estimated.
  * Raw frame BER is reported per cell.
* **API:**
  * An `ecc` field on capacity and embed.
  * `POST /api/v1/stego/image/robustness` (Operator, asynchronous 202, `media` queue).
  * `GET /api/v1/stego/robustness/options`.
  * Embed and extract summaries and the audit log record `ecc`, `container_version` and `ecc_corrections`.
* **Web:**
  * Embed has an ECC selector (locked for keyed algorithms and the stealth profile). Extract shows
    "Container v2 · n damaged bytes repaired".
  * New **Robustness Matrix** page: a colour-plus-symbol grid with a BER figure in each cell, a per-row
    survival count, and an "attacks nothing survived" callout.

## Measured matrix (384² natural-like cover, 128-byte probe, `none` vs `high`)
✓ = recovered and verified; (n) = bytes repaired by RS; ✗ x % = not recovered, with raw frame BER;
lost = embedding positions could not be re-read.

| Algorithm | ECC | PSNR dB | none | jpeg95 | jpeg90 | jpeg75 | noise1 | noise2 | impulse | brightness | rescale | crop |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `image.lsb.sequential.v1` | none | 75.1 | ✓ | ✗ 48.5% | ✗ 50.7% | ✗ 52.6% | ✗ 49.8% | ✗ 49.8% | ✗ 0.3% | ✓ | ✗ 50.3% | ✗ lost |
| `image.lsb.sequential.v1` | high | 71.1 | ✓ | ✗ 51.2% | ✗ 50.5% | ✗ 52.7% | ✗ 48.7% | ✗ 50.4% | ✓(5) | ✓ | ✗ 49.7% | ✗ lost |
| `image.lsb.random.v1` | none | 74.2 | ✓ | ✗ 49.1% | ✗ 50.3% | ✗ 50.0% | ✗ 49.0% | ✗ 51.8% | ✗ 0.1% | ✓ | ✗ 46.9% | ✗ lost |
| `image.lsb.random.v1` | high | — | n/a (keyed) | n/a (keyed) | n/a (keyed) | n/a (keyed) | n/a (keyed) | n/a (keyed) | n/a (keyed) | n/a (keyed) | n/a (keyed) | n/a (keyed) |
| `image.lsb.matching.v1` | none | 74.3 | ✓ | ✗ 50.5% | ✗ 50.2% | ✗ 48.9% | ✗ 50.1% | ✗ 49.3% | ✗ 0.2% | ✓ | ✗ 50.0% | ✗ lost |
| `image.lsb.matching.v1` | high | — | n/a (keyed) | n/a (keyed) | n/a (keyed) | n/a (keyed) | n/a (keyed) | n/a (keyed) | n/a (keyed) | n/a (keyed) | n/a (keyed) | n/a (keyed) |
| `image.lsb.k2.v1` | none | 73.3 | ✓ | ✗ 50.7% | ✗ 51.9% | ✗ 53.0% | ✗ 43.1% | ✗ 50.7% | ✗ 0.2% | ✓ | ✗ 48.7% | ✗ lost |
| `image.lsb.k2.v1` | high | 69.3 | ✓ | ✗ 49.9% | ✗ 49.1% | ✗ 50.6% | ✗ 44.5% | ✗ 49.3% | ✓(5) | ✓ | ✗ 47.6% | ✗ lost |
| `image.lsb.k3.v1` | none | 69.5 | ✓ | ✗ 49.6% | ✗ 47.6% | ✗ 49.2% | ✗ 35.5% | ✗ 47.5% | ✗ 0.2% | ✗ 33.3% | ✗ 44.6% | ✗ lost |
| `image.lsb.k3.v1` | high | 65.3 | ✓ | ✗ 49.0% | ✗ 48.6% | ✗ 50.2% | ✗ 36.8% | ✗ 45.8% | ✓(4) | ✗ 33.3% | ✗ 45.6% | ✗ lost |
| `image.lsb.adaptive.v1` | none | 75.2 | ✓ | ✗ 49.8% | ✗ 49.0% | ✗ lost | ✗ 50.8% | ✗ 52.5% | ✗ 42.3% | ✓ | ✗ 50.1% | ✗ lost |
| `image.lsb.adaptive.v1` | high | 71.2 | ✓ | ✗ 49.6% | ✗ 50.0% | ✗ lost | ✗ 48.6% | ✗ 49.9% | ✗ 38.7% | ✓ | ✗ 48.4% | ✗ lost |
| `image.dct.qim.v1` | none | 58.8 | ✓ | ✗ 7.7% | ✗ 38.6% | ✗ 38.2% | ✓ | ✗ 5.1% | ✗ 12.0% | ✓ | ✗ 6.2% | ✗ lost |
| `image.dct.qim.v1` | high | 55.1 | ✓ | ✗ 6.2% | ✗ 32.3% | ✗ 32.1% | ✓(2) | ✗ 4.4% | ✗ 12.9% | ✓ | ✗ 4.2% | ✗ lost |
| `image.dwt.haar.qim.v1` | none | 67.2 | ✓ | ✗ 50.7% | ✗ 45.3% | ✗ 43.2% | ✗ 15.4% | ✗ 43.5% | ✗ 0.6% | ✓ | ✗ 42.9% | ✗ lost |
| `image.dwt.haar.qim.v1` | high | 62.9 | ✓ | ✗ 49.2% | ✗ 45.3% | ✗ 37.6% | ✗ 15.1% | ✗ 43.2% | ✓(18) | ✓ | ✗ 40.8% | ✗ lost |
| `image.dct.luma.qim.v1` | none | 47.8 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✗ 13.8% | ✓ | ✓ | ✗ lost |
| `image.dct.luma.qim.v1` | high | 44.4 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✗ 15.4% | ✓ | ✓(1) | ✗ lost |

### What the matrix shows
* **LSB methods are fragile.** Every lossy operation pushes BER to 30–50 %, which is noise, and no ECC level
  helps. RS high does rescue impulse noise (0.1–0.6 % BER) for sequential, 2-bit, 3-bit and Haar.
* **Edge-adaptive LSB** loses its positions under JPEG q75, and noise reaches ≈ 40 % BER. Its embedding
  mask depends on texture, which the attacks change.
* **RGB DCT QIM** survives σ = 1 noise but fails every JPEG quality (6–39 % BER): chroma subsampling mixes
  channels.
* **Luma DCT QIM** survives all three JPEG qualities, noise, brightness and rescale. It fails impulse noise
  and crop. The price is PSNR (44–48 dB) and capacity (3 bits per 64 pixels).
* **Crop defeats every method.** Synchronisation (template or feature-based resynchronisation) is
  out of scope.

## Architecture changes
* `CapacityReport.ecc_nsym`, `ExtractedPayload.container_version`, `EmbedResult.ecc_nsym`.
* `pipeline.max_message_len` / `_overheads` account for RS parity and the 240-byte preamble.
* `Operation` summaries gain the ECC fields; the audit allow-list was extended.
* No schema migration was needed: the robustness report is stored in `Operation.result_summary` (JSONB).

## Files
* Engine: `codec/ecc.py`, `core/container.py` (v2), `pipeline.py`, `image/algorithms/block_qim.py`
  (`LumaDctQIM`), `robustness.py`, `cli.py` (`embed --ecc`, `robustness`).
* Backend: `apps/stego/serializers.py`, `views.py`, `urls.py`, `services/robustness.py`,
  `apps/operations/tasks.py` (`run_robustness`), `config/settings` (`UMBRA_MAX_ROBUSTNESS_IMAGE_PIXELS`).
* Frontend: `features/stego-image/robustness.ts`, `robustness-util.ts` (+ spec), and changes to `embed.ts`,
  `extract.ts`, `models.ts`, `api.service.ts`, `app.routes.ts` and `modules.ts`.
* E2E: `e2e/phase8_test.py`.
* Docs: [ecc-container-v2.md](../algorithms/ecc-container-v2.md), [luma-qim.md](../algorithms/luma-qim.md),
  and §8 of the [container spec](../phase-0/04-payload-container-spec.md).

## Commands
```
umbra embed cover.png out.png --text "..." --algorithm image.dct.luma.qim.v1 --ecc medium
umbra robustness cover.png --payload-bytes 128 --ecc none high
docker compose --profile e2e run --rm e2e python phase8_test.py
```

## Tests & results
| Suite | Result |
|---|---|
| Engine (`pytest -m "statistical or not statistical"`) | 381 passed; ruff and mypy clean |
| Backend (`pytest`) | 196 passed; ruff clean |
| Frontend (`ng test`, `ng build`) | 27 passed; build clean |
| E2E `phase8_test.py` | passed (matrix, header alignment, ECC embed → extract with v2) |

New tests cover:
* RS round trip at every level, including bursts.
* Interleaving.
* Too many errors → `PAYLOAD_CORRUPT`.
* Preamble survival at 5 % BER, where v1 fails at 1 %.
* v2 encrypted round trip with tamper detection.
* Rejection of keyed algorithms and stealth.
* Capacity accounting.
* A matrix row with lost positions does not abort the job.
* The API: ECC validation, robustness authorisation, limits and audit fields.

## Defects found and fixed during the phase
* Postgres rejected `Infinity` for `utilisation_pct` when usable capacity was 0; the value is now `null`.
* Majority-vote repairs were not counted in `ecc_corrections`.
* Edge-adaptive LSB raised `CAPACITY_EXCEEDED` while BER was being measured on an attacked image, which
  aborted the whole matrix job. That cell is now "positions lost".
* **Matrix columns were misaligned.** The attack label map is stored as JSONB, which sorts keys, so headers
  followed alphabetical order while cells followed run order. The column order is now taken from the cells,
  and the E2E asserts the first and last headers.

## Limitations
* ECC is image-only through the API; the engine supports it for audio, but there is no audio UI or API yet.
* There is no ECC for keyed algorithms or stealth: that needs a v2 public prefix (a future container v3).
* Nothing survives cropping or other geometric attacks.
* Luma QIM's Δ = 32 lattice is detectable, and the Phase 7 model was not trained on it.
* The matrix uses one cover per run, so its figures are examples, not population statistics.

## Recommended next phase
Phase 10 (cases, evidence, chain of custody, reports) before Phase 9 (video). Case management makes every
earlier result usable as evidence. Video builds on the same media-neutral pipeline.
