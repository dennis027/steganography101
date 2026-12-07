# Phase 9 Report: Video Steganography (lossless FFV1)

**Status:** Complete · 2026-12-07

## Implemented
* **Video covers** (`umbra.video.io`):
  * Input: MKV/WebM, MP4/MOV and AVI.
  * Decoded with ffmpeg to an RGB frame array `(frames, height, width, 3)`.
  * Output is always **FFV1 in Matroska**: planar RGB, intra-only, slice CRCs, metadata stripped.
  * Audio is stream-copied.
  * `LoadedVideo` implements the media-neutral `CarrierMedia` protocol, so capacity, framing,
    encryption, compression, ECC, the stealth profile and integrity checks all work unchanged.
* **Algorithms:**
  * `video.ffv1.lsb.v1` (code 64): sequential.
  * `video.ffv1.lsb.random.v1` (code 65): keyed permutation across all frames.
  * Both reuse the audio sample-LSB implementation over a 4-D array.
* **Quality metrics:** PSNR over all frames, changed values, frames changed, and max change.
* **Capacity report:** gains `frames` (video only).
* **Hardened ffmpeg invocation:**
  * the forced demuxer
  * `-protocol_whitelist file`
  * a decoder allow-list
  * limits checked before and after decoding
  * absolute binary paths
  * timeouts
  * no stderr leakage

  See [video-ffv1-lsb.md](../algorithms/video-ffv1-lsb.md).
* **API** (synchronous, like images and audio, because passwords never enter the queue):
  * `POST /api/v1/stego/video/capacity` (Operator, Investigator).
  * `POST /api/v1/stego/video/embed` (Operator).
  * `POST /api/v1/stego/video/extract` (Operator, Investigator).
  * Operation kinds are `VIDEO_EMBED` and `VIDEO_EXTRACT`.
  * Limits: `UMBRA_MAX_SYNC_VIDEO_BYTES` (64 MiB), `UMBRA_MAX_SYNC_VIDEO_PIXEL_FRAMES` (30 M) and
    `UMBRA_MAX_SYNC_VIDEO_FRAMES` (1,800).
* **Web:**
  * "Video Steganography" and "Video Extraction" modules, which were Planned until now.
  * The shared embed and extract pages gain a video mode:
    * server-probed cover details (frames, size, fps, source codec, audio);
    * an honest "no preview" note, because browsers cannot play FFV1;
    * video quality stats (frames changed);
    * a `Download stego MKV` button.
* **Cases:** registered video evidence is shown as not analysable, and the API refuses with a clear 415.
  The detectors cover images and WAV only.

## Measured
A 3 s 640×360 30 fps H.264 + AAC clip (0.33 MB) has 7.78 MB of usable capacity. Its FFV1 output is
4.10 MB (12× the input). Decode takes 0.4 s, embed 2.5 s (including Argon2id), encode 0.7 s and extract
1.0 s. The output video stream is `ffv1`, the audio stream is `aac` (copied), and the payload is
SHA-256 verified.

## Architecture changes
* `umbra.video` package: `io.py` and `algorithms/`. Registry codes 64 and 65 (video range 64–95).
* `umbra.metrics.video.VideoQuality`.
* `umbra.media.load_media` and `save_media` dispatch video by magic bytes.
* `CapacityReport.frames`.
* Backend: `stego._load` and `_image_props` handle video; `PLANNED_ALGORITHMS` is now empty.
* Frontend: `Media` gains `'video'`.
* No database migration was needed: the `VIDEO_*` operation kinds already existed.

## Tests & results
| Suite | Result |
|---|---|
| Engine `test_video.py` (backend image, which has ffmpeg) | 12 passed |
| Engine full suite (host, without ffmpeg: video skipped) | 363 passed, 12 skipped; ruff and mypy clean |
| Backend `pytest` | 243 passed; ruff clean |
| Frontend | 30 passed; build clean |
| E2E `phase9_test.py` | passed |

What the tests cover:
* **Engine:**
  * Registry codes and container sniffing.
  * The FFV1 round trip is **bit-exact**.
  * Embed and extract with both algorithms; the keyed variant changes most frames.
  * Capacity frames.
  * An H.264 + AAC source becomes FFV1 + AAC, with a lossy-source warning and the payload intact.
  * An H.264 re-encode destroys the payload (`NO_PAYLOAD_FOUND`).
  * Limits are enforced before decoding.
  * Hostile inputs are rejected: garbage behind the Matroska magic, an HLS playlist behind an MP4
    `ftyp`, a broken AVI, and a PNG sent to the video loader.
* **Backend** (`test_video_stego.py`):
  * Capacity.
  * Embed, download and extract with both algorithms; the stored file is `video/x-matroska`.
  * Audit details carry `media: video` and no password.
  * A lossy cover produces a warning.
  * WAV and PNG sent to the video endpoint return 415; the pixel-frame cap returns 413.
  * Authorisation-matrix rows for the three endpoints.
* **E2E:**
  * A pure-Python **uncompressed AVI** cover; its probe shows "rawvideo in avi" and "24 frames × 96 × 64".
  * Keyed embed; all 24 frames changed; the download starts with the EBML magic.
  * Extraction recovers the message as `video.ffv1.lsb.random.v1`.
  * An investigator sees Video Extraction but not Video Steganography.

## Limitations
* **Fragile by design.** Any lossy re-encode (uploading to a video site, trimming in a lossy editor)
  destroys the payload. There is no robust video algorithm (for example motion-vector or DCT-domain
  embedding).
* **Large output.** Lossless FFV1 is typically 10–50× larger than the delivery codec.
* **Synchronous limits.** Requests are capped at about 30 M pixel-frames (about 4 s of 640×360 at 30 fps).
  Longer clips would need an asynchronous design that still keeps the password out of the queue, such
  as client-side key derivation.
* **No video steganalysis.** The Phase 6 and 7 detectors are not applied per frame.
* **Colour handling.** YUV sources are converted to 8-bit RGB once (the cover is the converted frames).
  Above-8-bit sources are reduced to 8 bits.
* **Exact timing.** Variable-frame-rate inputs are written at their average rate, and subtitle and data
  streams are dropped.

## Recommended next phase
Phase 11: dashboard aggregates (operations, cases, evidence integrity), a system-settings page, and the
remaining UI polish. Then Phase 12 (hardening) and Phase 13 (deployment, demo seed, final report).
