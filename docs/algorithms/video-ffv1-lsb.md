# Video frame LSB with lossless FFV1 output

| | `video.ffv1.lsb.v1` (code 64) | `video.ffv1.lsb.random.v1` (code 65) |
|---|---|---|
| Slots | every RGB value of every frame, in storage order (frame, row, column, channel) | the same slots under a keyed Feistel permutation; identity on the first 512 (spec §3.6) |
| Capacity | 1 bit per value: frames × width × height × 3 bits | same, if the clip has more than 512 values |
| Change per value | ±1 at most | ±1 at most |
| Where the changes go | the first frames only | spread over the whole clip |
| Password | optional (encryption) | required (positions and encryption) |

The two algorithms are the WAV sample-LSB algorithms applied to a 4-D frame array, so they share
tested code. Framing, encryption, compression and ECC come from the media-neutral pipeline, which is
the same container as for images and audio.

## Why the output is always FFV1

LSB data survives only if every frame is stored bit-exactly. Every common delivery codec (H.264, HEVC,
VP9, AV1) is lossy: one re-encode destroys the payload. The test suite demonstrates this: an H.264 CRF 18
re-encode of a stego clip gives `NO_PAYLOAD_FOUND`. Umbra therefore always writes:

* **FFV1 level 3**, intra-only (`-g 1`), with per-slice CRCs;
* in **planar RGB** (`gbrp`), so there is no chroma subsampling or colour-space rounding;
* inside **Matroska** (`.mkv`), with metadata stripped (`-map_metadata -1`) and bit-exact flags set.

A lossy input (MP4/H.264, WebM/VP9…) is decoded once to 8-bit RGB. **Those decoded frames are the
cover**, and PSNR is measured against them, not against the original compressed file. The UI and API
say so in a warning. Any audio stream is **copied unchanged** (`-c:a copy`). It carries no payload. If
Matroska cannot hold the audio codec, the output has no audio and the response says so.

## Measured (3 s, 640×360, 30 fps, H.264 CRF 23 + AAC input)

| | |
|---|---|
| Input | 0.33 MB |
| FFV1 output | 4.10 MB (about 12× larger: lossless video is large) |
| Usable capacity (encrypted, keyed) | 7.78 MB |
| Timings | decode 0.4 s · embed 2.5 s (including Argon2id) · encode 0.7 s · extract 1.0 s |

## Handling untrusted video

ffmpeg is a large parser. `umbra.video.io` applies these controls:

1. **Container sniffing.** The container is identified from its magic bytes (EBML, `ftyp`, `RIFF…AVI `),
   and the matching demuxer is forced with `-f matroska|mov|avi`. ffmpeg never auto-probes, so a
   playlist (HLS/`concat`) or image-sequence format cannot be smuggled in.
2. **Protocol restriction.** `-protocol_whitelist file` (`file,pipe` for encoding): no network and no
   nested protocols. Input goes to a private temporary directory.
3. **Decoder allow-list.** ffprobe must report one of a fixed set of in-tree codecs. Anything else is
   `UNSUPPORTED_MEDIA`.
4. **Limits before decoding.** Width and height ≤ 4096, fps ≤ 240, frames ≤ 1,800 and
   frames × width × height ≤ 30 million for synchronous API requests (`UMBRA_MAX_SYNC_VIDEO_*`). The
   decoded byte count is checked again afterwards (`-frames:v cap+1`).
5. **No shell; absolute binary path; timeouts.** Every subprocess has a timeout. ffmpeg's stderr is never
   returned to clients.
6. **Synchronous by design.** Embed and extract run in the request, as for images and audio, because
   passwords must not travel through the task queue (ADR-003). The pixel-frame cap keeps request memory
   bounded (the decoded frames are held about 3 times over).

## Detectability

This is plain LSB replacement on RGB values. The Phase 6 detectors would find it frame by frame, and
the sequential variant leaves the first frames heavily modified. The keyed variant spreads changes
thinly across the clip, which lowers per-frame rates but does not make it statistically invisible.
Video steganalysis (applying the detectors per frame) is not implemented; see the Phase 9 limitations.
