# Phase 5 Report: Audio Steganography (WAV)

**Status:** Complete · 2026-12-07

## Implemented
* **Strict WAV reader/writer** (`umbra.audio.io`): RIFF/WAVE integer PCM, 8/16/24/32-bit, 1–8 channels,
  EXTENSIBLE support, bounds-checked chunks, frame limit checked before decoding, canonical output.
* **Algorithms:** `audio.wav.lsb.v1` (sequential sample LSB, code 32) and `audio.wav.lsb.random.v1`
  (keyed Feistel positions, code 33). Both are dtype-preserving and touch only bit 0.
* **Audio metrics** (`umbra.metrics.audio`): SNR, PSNR re full scale, changed samples, maximum change.
* **Content-sniffed media loading** (`umbra.media`); CLI `embed`/`extract`/`capacity` accept WAV covers with a
  per-media default algorithm.
* **API:** `POST /api/v1/stego/audio/{capacity,embed,extract}`. These share the image service code. Operations are recorded as
  `AUDIO_EMBED`/`AUDIO_EXTRACT` and audited with `media: "audio"`. Limits: 128 MiB upload and 10 min at 48 kHz
  for synchronous (password-bearing) requests; Nginx body limit raised to 130 MiB.
* **Web:** Audio Steganography (Operator) and Audio Extraction (Operator, Investigator) pages, with an audio player,
  waveform, an audio capacity report, SNR/PSNR results, side-by-side players and a "where samples changed" strip.

## Architecture changes
* **Media-neutral core.** `CarrierAlgorithm` and the registry moved to `umbra.core.algorithm` and `umbra.core.registry`,
  and lookups filter by media. The pipeline works on a `CarrierMedia` protocol (`carrier`, `with_carrier`,
  `dimensions`, `quality`, `media`), implemented by `LoadedImage` and `LoadedAudio`. Container, crypto,
  stealth and keyed permutation code is unchanged and shared.
* Algorithm code ranges: image 1–31, audio 32–63, video 64–95.
* `CapacityReport` gained `media`, `sample_rate` and `duration_s`.
* Backend: `services/image_stego.py` → `services/stego.py`, parameterised by media; audio views are subclasses with
  `media = "audio"`. Serializers default the algorithm by media and reject an algorithm from another media (400).
  A file of the wrong type for the endpoint is rejected with 415.
* Frontend: the Embed and Extract pages are media-aware through route data (`MEDIA_UI`); a small TypeScript WAV parser drives
  the display only, because `decodeAudioData` resamples and would hide exact sample changes.

## Tests & results
| Suite | Result |
|---|---|
| Engine | **284 passed** (+2 robustness) · 92 % coverage (audio I/O 96 %, algorithms 100 %) · ruff + mypy --strict clean |
| Backend | **135 passed** · 92 % coverage (authz matrix now 12 endpoints × 6 roles) |
| Frontend | **17 passed**; production build clean |
| E2E | Phase 5 **PASSED** (keyed audio embed → download WAV → wrong password → extract → investigator nav); Phase 3.5 and Phase 4 regressions **PASSED** |

Notable tests:
* Lossless round trip for 8/16/24/32-bit × 1/2/6 channels; 24-bit sign extension; interoperability with Python's
  `wave` in both directions.
* 13 malformed inputs rejected (float, MP3 tag, 12-bit, 0 or 9 channels, zero rate, bad alignment, data before fmt, missing
  data, short fmt, chunk past end, RF64, not RIFF); frame limit enforced before decoding.
* Property test: random 8/16/24-bit, 1–3-channel covers × any payload that fits round-trip through WAV bytes.
* Golden vectors for both audio sample layouts and the canonical WAV writer.
* API: media mismatches (image algorithm on the audio endpoint and vice versa, PNG to audio, WAV to image), float WAV → 415,
  frame and byte limits → 413, downloads served as `audio/wav`, stored files classified `AUDIO`.

## Defects found and fixed during the phase
1. Waveform canvas drawn before Angular applied its size binding, which clears the canvas, so it rendered blank. Found by
   inspecting the E2E screenshot; fixed with static canvas size and `afterRenderEffect`.
2. CSS custom properties read for canvas colours included a leading space and were silently ignored.
3. Nav: `stego/audio` stayed highlighted on `stego/audio/extract`. Exact matching is now used only for modules that have nested modules.

## Limitations
* Fragile by design: any lossy encoding, resampling, gain change or edit destroys the payload. Robustness is not claimed.
* SNR depends on loudness: about 78 dB for a −12 dBFS tone, about 30 dB at −60 dBFS. Quiet passages and digital silence
  expose the embedding.
* Output keeps only `fmt `/`data`; metadata chunks are dropped (with a warning). The original is kept in the store.
* No audio comparison dashboard (two algorithms; the same metrics are shown on the embed page).
* Float WAV, AIFF, FLAC and RF64 are not supported.

## Recommended next phase
Phase 6: statistical steganalysis (chi-square, RS, SPA, histogram/LSB-plane views) for images, plus the same
pairs-of-values test for WAV samples. This fills the comparison dashboard's detectability column.
