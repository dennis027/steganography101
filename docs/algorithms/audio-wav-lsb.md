# Audio: WAV sample LSB

| | `audio.wav.lsb.v1` (code 32) | `audio.wav.lsb.random.v1` (code 33) |
|---|---|---|
| Carrier | integer PCM samples, interleaved (frame-major, then channel) | same |
| Positions | sequential | keyed Feistel permutation; identity on the first 512 slots |
| Capacity | 1 bit per sample value (frames × channels) | same, if > 512 samples |
| Change per sample | ±1 quantisation step (bit 0 only) | same |

Algorithm codes 32–63 are reserved for audio. The container, encryption, stealth profile and keyed
permutation are exactly the image ones: algorithms only see a carrier array (`umbra.core.algorithm`).

## Input: strict WAV parsing (`umbra.audio.io`)
* RIFF/WAVE only; RF64, AIFF, IEEE float (tag 3), compressed formats (MP3-in-WAV, ADPCM…) → `UNSUPPORTED_MEDIA`.
* PCM (tag 1) or EXTENSIBLE with the PCM sub-format GUID; 8-bit unsigned, 16/24/32-bit signed little-endian.
* Every chunk size is bounds-checked; `fmt ` must precede `data`; block alignment must equal channels × width.
* Channels ≤ 8, 1 Hz ≤ rate ≤ 768 kHz; frame count checked **before** decoding (API: ≤ 10 min at 48 kHz).
* A truncated data chunk is accepted with a warning (the bytes present are used).
* Output is canonical: only `fmt ` + `data`. LIST/bext/cue chunks are **not** copied, and a warning says so.
  The original upload is preserved unchanged in the content-addressed store.

Why not `soundfile`/libsndfile: a 200-line parser whose every length check is visible and tested (13 malformed-input
cases) was preferred for an attack-surface-sensitive input path. The stdlib `wave` module is used in tests to
check interoperability in both directions.

## Measured (10 s stereo 44.1 kHz 16-bit, full capacity: 110,250 bytes)
| Cover level | SNR | PSNR (re full scale) |
|---|---|---|
| −12 dBFS tone | 78.3 dB | 93.3 dB |
| −40 dBFS tone | 50.3 dB | 93.3 dB |
| −60 dBFS tone | 30.3 dB | 93.3 dB |

The embedding noise has a fixed level (about −98 dBFS RMS for 16-bit audio), so **SNR falls as the cover gets
quieter**. In near-silent passages the noise floor rises above the signal's own LSB behaviour. That is the main
audibility *and* detectability weakness of sample LSB, and the reason the keyed variant spreads changes
instead of concentrating them in the opening seconds. Digital silence (all-zero samples) gets an SNR of 0 dB by
convention, and is a strong detection signal.

Speed: sequential embedding and extraction are effectively instantaneous; keyed at full capacity ≈ 0.26 s embed /
0.22 s extract for 882,000 samples.

## Robustness: not claimed
Any lossy encoding (MP3, AAC, Opus), resampling, gain change, normalisation, dithering or editing destroys the
payload, which is reported as `PAYLOAD_CORRUPT`, or `AUTHENTICATION_FAILED` for keyed embedding. Only bit-exact
copies of the WAV survive. Error correction (Phase 8) does not change this for lossy codecs.

## Detectability (measured in Phase 6)
Like image LSB replacement, sample LSB replacement equalises pairs of values (2k, 2k+1) in the sample histogram,
which chi-square and RS-style tests can detect. Keyed positions do not remove that signature at high payloads.
