# 04 — Payload Container Specification (draft v1)

Status: Phase 0 **draft**. It is frozen at the end of Phase 1 (plaintext parts)
and Phase 2 (crypto parts). Any later change bumps the container version.
Decoders must keep reading every version ever released.

All integers are **big-endian, unsigned**. Bits are written **MSB-first** within
each byte.

---

## 1. Layering

```
┌──────────────────────────────────────────────────────────────┐
│ Carrier positions (chosen by algorithm + optional key)       │
│  ┌────────────────────────────────────────────────────────┐  │
│  │ Container frame  = Header ‖ Body(after ECC)            │  │
│  │   Body (pre-ECC) = AEAD(InnerPayload) or InnerPayload  │  │
│  │     InnerPayload = inner header ‖ TLV metadata ‖ data  │  │
│  │       data       = compress?(original bytes)           │  │
│  └────────────────────────────────────────────────────────┘  │
└──────────────────────────────────────────────────────────────┘
```

Processing order for embedding: **compress → build inner → encrypt → ECC →
frame → embed**. Extraction reverses it. The order is mandatory:

- Compression must precede encryption, because ciphertext does not compress.
- ECC must follow encryption, so bit errors are corrected *before* GCM tag
  verification. A single uncorrected bit flip fails authentication.

---

## 2. Profiles

| Profile | Magic in clear | Password | Purpose |
|---|---|---|---|
| `marked` | Yes (`UMBR`) | Optional | Default for education and forensics. The platform can positively identify its own payloads (FR-SA-09) and give precise errors ("encrypted, password required") |
| `stealth` | No | **Required** | No fixed structure. Without the password, the embedded stream is computationally indistinguishable from random bits. Wrong password and no payload are deliberately **indistinguishable** |

---

## 3. `marked` profile, container version 1

### 3.1 Fixed header (20 bytes)

| Off | Size | Field | Values |
|---|---|---|---|
| 0 | 4 | `magic` | `0x55 0x4D 0x42 0x52` ("UMBR") |
| 4 | 1 | `version` | `0x01` |
| 5 | 1 | `flags` | bit0 `COMPRESSED`, bit1 `ENCRYPTED`, bit2 `ECC`, bit3 `KEYED_POSITIONS`, bits4–7 reserved = 0 |
| 6 | 2 | `algo_code` | Numeric code of the embedding algorithm (registry table). Used as a consistency check |
| 8 | 1 | `kdf_id` | 0 = none, 1 = Argon2id |
| 9 | 1 | `aead_id` | 0 = none, 1 = AES-256-GCM |
| 10 | 1 | `ecc_id` | 0 = none, 1 = Reed–Solomon GF(2⁸), 2 = Hamming(7,4) |
| 11 | 1 | `ecc_param` | RS: parity symbols per 255-byte block (`nsym`), else 0 |
| 12 | 4 | `body_len` | Length in bytes of the Body as embedded (after ECC) |
| 16 | 4 | `header_crc32` | CRC-32 (IEEE) of bytes 0–15 |

### 3.2 Crypto block (present only if `kdf_id ≠ 0`; 34 bytes)

| Off | Size | Field | Notes |
|---|---|---|---|
| 20 | 4 | `argon2_m_kib` | Memory cost in KiB. Default 65536 (64 MiB) |
| 24 | 1 | `argon2_t` | Iterations. Default 3 |
| 25 | 1 | `argon2_p` | Lanes. Default 4 |
| 26 | 16 | `salt` | CSPRNG (`os.urandom`), unique per embedding |
| 42 | 12 | `nonce` | CSPRNG, unique per embedding |

The defaults follow RFC 9106 §4, second recommended option (Argon2id, t=3,
p=4, m=64 MiB).

### 3.3 Body integrity field (4 bytes, always present, after header/crypto block)

| Size | Field | Notes |
|---|---|---|
| 4 | `body_crc32` | CRC-32 of the embedded Body bytes (post-ECC) |

Why a CRC when GCM already authenticates? It lets the decoder distinguish
**"payload corrupted"** (CRC fails) from **"wrong password / tampered"** (CRC
passes, tag fails). The CRC is computed over ciphertext and reveals nothing
about the plaintext.

Total overhead: 24 bytes (plaintext) or 58 bytes + 16-byte GCM tag (encrypted),
plus the inner header below.

### 3.4 Body
- Not encrypted: Body = InnerPayload (then ECC if flagged).
- Encrypted: Body = `AES-256-GCM(key=k_enc, nonce, plaintext=InnerPayload,
  aad=header‖crypto_block)` = ciphertext ‖ 16-byte tag, then ECC if flagged.
- Binding the header as AAD means flipping any flag or KDF parameter makes
  authentication fail. No downgrade or parameter-tampering attack is possible.

### 3.5 Key derivation
```
master  = Argon2id(password_utf8_NFC, salt, m, t, p, out_len=32)
k_enc   = HKDF-SHA256(master, salt=∅, info="umbra/v1/aead",  L=32)
k_perm  = HKDF-SHA256(master, salt=∅, info="umbra/v1/perm",  L=32)   # Phase 4 keyed positions
k_mask  = HKDF-SHA256(master, salt=∅, info="umbra/v1/lenmask", L=4)  # stealth only
```
The password is Unicode-normalised (NFC) so the same password typed on
different OSes derives the same key.

Nonce uniqueness: the salt is fresh per embedding, so `k_enc` is fresh per
embedding. A random 96-bit nonce is therefore defence in depth; nonce reuse
across messages would need an Argon2 output collision.

### 3.6 Keyed positions and the chicken-and-egg problem
With pseudorandom or adaptive algorithms the receiver needs the key to find the
bits, but the salt is needed to derive the key. **Resolution:** the fixed header,
crypto block and body CRC (the *preamble*) are always embedded at **public**
positions: the first `8 × preamble_len` positions in the algorithm's canonical
(unkeyed) order. Everything after uses the `k_perm`-seeded order, excluding the
preamble positions. Salt and nonce are random, so revealing their locations
leaks nothing beyond the `marked` profile's magic, which is public by design.

---

## 4. InnerPayload (version 1)

| Size | Field | Notes |
|---|---|---|
| 1 | `inner_version` | `0x01` |
| 1 | `content_type` | 1 = UTF-8 text, 2 = file |
| 1 | `compression` | 0 = none, 1 = zlib (level 9) |
| 2 | `meta_len` | Total bytes of TLV records |
| var | TLV records | `type(1) ‖ len(2) ‖ value` |
| 4 | `data_len` | Length of (possibly compressed) data |
| var | `data` | |

TLV types:

| Type | Name | Value | Required |
|---|---|---|---|
| 0x01 | `filename` | UTF-8, ≤ 255 bytes, sanitised on *both* write and read | file |
| 0x02 | `declared_mime` | ASCII, ≤ 127 bytes. Informational only and **never trusted** | no |
| 0x03 | `original_size` | u64, uncompressed size | yes |
| 0x04 | `sha256` | 32 bytes over **original, uncompressed** data | yes |
| 0x05 | `created_at` | u64 Unix seconds. **Off by default** (privacy: leaks timing) | no |

Unknown TLV types are skipped (forward compatibility). Duplicate types make the
payload invalid.

Compression is applied only if it reduces size (FR-CRY-01). Decompression uses
`zlib.decompressobj().decompress(data, max_length=original_size)` and fails if
`original_size` exceeds the configured maximum or the output size mismatches.
This is the zip-bomb defence.

---

## 5. `stealth` profile, version 1

Layout (no magic, no plaintext fields):

| Size | Field |
|---|---|
| 16 | `salt` (random) |
| 4 | `len_masked` = `body_len XOR k_mask` |
| 12 | `nonce` (random) |
| var | `ciphertext ‖ tag` (AAD = `salt ‖ len_masked ‖ nonce ‖ "umbra/stealth/v1"`) |

- Argon2 parameters are **fixed by the profile version** (not stored). The
  stealth-v1 values are the defaults in §3.2.
- The InnerPayload is identical to §4.
- Decoding: read salt → derive keys → unmask length → bound-check it against
  capacity → read the rest → AEAD open. Any failure returns the single error
  `NO_PAYLOAD_OR_WRONG_PASSWORD`.
- ECC in stealth mode (Phase 8) uses RS parameters fixed by the profile version.

---

## 6. Decoder safety limits (untrusted input)

| Check | Limit (default, configurable downward only) |
|---|---|
| `version`, `inner_version` | Must be a known value |
| Reserved flag bits | Must be 0 |
| `body_len` | ≤ remaining carrier capacity |
| `argon2_m_kib` | 8 192 ≤ m ≤ 262 144 (8–256 MiB) |
| `argon2_t` | 1 ≤ t ≤ 10 |
| `argon2_p` | 1 ≤ p ≤ 8 |
| `original_size` | ≤ 64 MiB (`UMBRA_MAX_PAYLOAD_BYTES`) |
| `meta_len` | ≤ 4 096 |
| `filename` | Strip path components, control chars, leading dots; reserve Windows device names; ≤ 255 bytes; fall back to `payload.bin` |
| All length fields | Checked against the remaining buffer before slicing |

The KDF bounds stop a crafted stego image from asking for 4 GiB of Argon2
memory, which would be a denial of service against the extraction endpoint.

---

## 7. Error codes surfaced by the decoder

| Code | Meaning |
|---|---|
| `NO_PAYLOAD_FOUND` | Magic absent (marked profile) |
| `HEADER_CORRUPT` | Header CRC mismatch |
| `UNSUPPORTED_VERSION` | Unknown container or inner version |
| `PASSWORD_REQUIRED` | Encrypted flag set, no password supplied |
| `PAYLOAD_CORRUPT` | Body CRC mismatch, or ECC could not correct |
| `AUTHENTICATION_FAILED` | GCM tag invalid (wrong password or tampering) |
| `NO_PAYLOAD_OR_WRONG_PASSWORD` | Stealth profile, any failure |
| `INTEGRITY_MISMATCH` | SHA-256 of recovered data ≠ stored hash |
| `LIMIT_EXCEEDED` | A safety limit from §6 was hit |

---

## 8. Container version 2: error-corrected (implemented in Phase 8)

v1 protects the header with a CRC only, so a single flipped bit makes extraction fail. Container v2 is used
**only** when the operator asks for error correction. v1 remains the default, and every v1 stego file still
decodes. The full specification is in [ecc-container-v2.md](../algorithms/ecc-container-v2.md). In short:

* The **robust preamble** (240 bytes) is a fixed 56-byte core encoded with RS(80, 56) (24 parity bytes),
  written **3 times**. The decoder takes a bitwise majority vote over the copies and then RS-decodes, with no
  flags read beforehand.
* The **body** (InnerPayload, or its AES-GCM ciphertext) is split into RS codewords of ≤ 255 bytes with
  16, 32 or 64 parity bytes (`low`, `medium`, `high`). The codewords are byte-interleaved.
* Not available with keyed-position algorithms or the stealth profile. Both need a key-independent public
  prefix, which v2 does not provide yet.

---

## 9. Bit placement for `image.lsb.sequential.v1`

- The image is normalised to an `H × W × C` uint8 array with C ∈ {1 (L), 3 (RGB)}.
  For RGBA, only RGB is used.
- Canonical order is row-major, then channel: `(y=0,x=0,R), (0,0,G), (0,0,B),
  (0,1,R), …`.
- Frame bit *i* replaces the LSB of the *i*-th canonical position.
- Capacity in bits = `H × W × C_used × k` (k = bits per channel, 1 for v1).

---

## 10. Test vectors (to be produced in Phases 1–2)

`engine/tests/golden/` will hold deterministic vectors: a fixed 16×16 cover, a
fixed payload, and fixed salt/nonce (injected via a test-only RNG seam) →
expected frame bytes and expected stego PNG pixel hash. The vectors pin the
format so later refactors cannot silently change it.
