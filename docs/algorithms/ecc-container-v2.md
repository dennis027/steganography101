# Error correction and container v2

Phase 8 adds optional Reed–Solomon (RS) error correction, so a payload can survive lossy processing of the
stego file. When the operator selects ECC, the embedded frame uses **container version 2**. Without ECC,
frames are byte-for-byte identical to Phase 1–7 output (container v1).

## Levels

| Level | Parity bytes per 255-byte codeword | Corrects per codeword | Body overhead |
|---|---|---|---|
| `none` | 0 | — | 0 % (container v1) |
| `low` | 16 | 8 byte errors | ≈ 6.7 % |
| `medium` | 32 | 16 byte errors | ≈ 14.3 % |
| `high` | 64 | 32 byte errors | ≈ 33.5 % |

The message is split into chunks of `255 − nsym` bytes (the last one is shortened) and each chunk becomes one
RS codeword over GF(2⁸) (`reedsolo`). The codewords are then **byte-interleaved**: byte 0 of every codeword,
then byte 1, and so on. A burst of damaged carrier positions, such as one JPEG block, is therefore spread
across many codewords instead of overwhelming one.

## Frame layout

```
[ robust preamble: 240 bytes ][ interleaved RS codewords of the body ]
```

### Robust preamble

A fixed 56-byte core (`>4sBBBBBBIIIBB16s12sI`):

| Field | Bytes | Notes |
|---|---|---|
| magic | 4 | `UMBR`, as in v1 |
| version | 1 | `2` |
| flags | 1 | v1 flag bits; `KEYED_POSITIONS` is rejected |
| algo_code | 1 | registry code |
| ecc_id | 1 | `1` = Reed–Solomon |
| nsym | 1 | 16, 32 or 64; anything else is rejected |
| reserved | 1 | must be 0 |
| body_len | 4 | must equal `encoded_length(message_len, nsym)` |
| message_len | 4 | body length before ECC |
| m_kib, t, p | 4 + 1 + 1 | Argon2id parameters, all zero when not encrypted |
| salt, nonce | 16 + 12 | all zero when not encrypted |
| body_crc | 4 | CRC-32 of the body before ECC |

The core is encoded as **RS(80, 56)** (24 parity bytes, correcting 12 byte errors), and the 80-byte codeword
is written **three times**. To decode, the decoder:

1. takes a bitwise majority vote over the three copies;
2. RS-decodes the voted codeword;
3. validates every field, with the same limits as v1 (KDF bounds, payload length, crypto fields zero when
   unencrypted).

Because its parameters are fixed, the preamble can be decoded before anything else is known. In tests it is
reliable up to about **5 % random bit errors**. The repair count reported to the user includes bytes fixed by
the vote and bytes fixed by RS.

### Body

* **Not encrypted:** `RS(InnerPayload)`.
* **Encrypted:** `RS(AES-256-GCM(InnerPayload))`. The associated data is the preamble core without
  `body_crc`, so the GCM tag authenticates every header field. `body_crc` is computed after sealing.

When decoding, a codeword with too many errors raises `PAYLOAD_CORRUPT`. Output that decodes is then checked
against `body_crc`, against the GCM tag (if encrypted), and against the InnerPayload SHA-256. Wrong data is
never returned silently.

## Detection order on extract

When the platform extracts a payload, it first tries the v1 header. If that fails with `NO_PAYLOAD_FOUND` or
`HEADER_CORRUPT`, it tries the v2 robust preamble. A v1 decoder that meets a v2 frame reports
`UNSUPPORTED_VERSION`, never wrong data.

## Restrictions

* **Keyed algorithms** (`image.lsb.random.v1`, `image.lsb.matching.v1`) need a key-independent public prefix
  (512 slots) to find the header. The v2 preamble does not fit in that prefix, so the API refuses this
  combination with a field error.
* **Stealth profile:** a 240-byte repeated preamble is a visible structure, which defeats the purpose of
  stealth. This combination is refused too.

## What ECC can and cannot do

RS corrects byte errors and does **not** create robustness on its own. As a rough guide, `high` repairs
about 1–1.5 % raw bit error rate (BER). LSB methods see **30–50 % BER** after any JPEG compression or
resampling. That is pure noise, and no code rate fixes it. The robustness matrix
([phase-8 report](../phases/phase-8.md)) measures this directly, and its results drove the addition of
`image.dct.luma.qim.v1` ([luma QIM](luma-qim.md)).
