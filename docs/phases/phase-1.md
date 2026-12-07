# Phase 1 Report: Core Image Steganography Engine

**Status:** Complete · 2026-12-07

## Implemented
| Component | File |
|---|---|
| Container v1 (marked): magic, version, flags, lengths, header/body CRC32, decoder limits | `engine/src/umbra/core/container.py` |
| Inner payload TLV (size, SHA-256, filename, MIME) | same |
| Bit packing (MSB-first, vectorised) | `core/bits.py` |
| Typed errors with stable codes | `core/errors.py` |
| Safe image I/O: magic sniffing, bomb limits, palette/1-bit conversion, 16-bit rejection, alpha passthrough | `image/io.py` |
| `image.lsb.sequential.v1` + registry + auto-detection | `image/algorithms/` |
| Capacity report (theoretical bits, overhead, usable, utilisation, rate) | `pipeline.py` |
| MSE/PSNR/SSIM, difference map | `metrics/image.py` |
| CLI `umbra algorithms|capacity|embed|extract` | `cli.py` |

## How it works
`payload → InnerPayload (TLV + SHA-256) → frame (header ‖ CRC ‖ body) → bits → LSB of R,G,B in raster order`.
Extraction reads the 20-byte header first (fixed slots), validates magic/CRC/version/length against
capacity, then reads the body, checks its CRC, decodes and verifies SHA-256.

## Tests & results
- Unit, property-based (hypothesis, 200 examples), golden vectors, CLI tests: **all pass**.
- Original cover bytes/pixels unchanged after embedding (hash assertion).
- **PSNR at full capacity: 51.1 dB**, matching theory `10·log10(255²/0.5)`.
- Distinct error codes verified: `NO_PAYLOAD_FOUND`, `HEADER_CORRUPT`, `PAYLOAD_CORRUPT`,
  `UNSUPPORTED_VERSION`, `INTEGRITY_MISMATCH`, `CAPACITY_EXCEEDED`.
- Hypothesis found an edge case (covers smaller than overhead); behaviour is correct, now covered by an explicit test.

## Commands
```bash
.venv/bin/umbra embed cover.png out.png --text "hello"
.venv/bin/umbra extract out.png
cd engine && ../.venv/bin/pytest -q && ../.venv/bin/mypy src
```

## Known limitations
- Sequential LSB has zero robustness and is trivially detectable (by design; it is the steganalysis baseline).
- The marked header is a fixed signature (stealth profile added in Phase 2).
