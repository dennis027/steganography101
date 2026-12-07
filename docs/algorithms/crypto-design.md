# Cryptographic Design (Phase 2)

Implements FR-CRY-01…07. The byte layout is in
[docs/phase-0/04-payload-container-spec.md](../phase-0/04-payload-container-spec.md).
Code is in `engine/src/umbra/crypto/` and `engine/src/umbra/codec/compression.py`.

## Workflow

| Step | Embedding | Extraction |
|---|---|---|
| 1 | User supplies message/file and (optionally) a password | Recipient supplies stego image and password |
| 2 | Build InnerPayload: metadata TLVs + SHA-256 of the *original* data | Read the preamble at public slots: header, KDF params, salt, nonce, body CRC |
| 3 | Compress with zlib **only if smaller** | Validate KDF params against hard bounds **before** running Argon2 |
| 4 | `salt ← urandom(16)`, `nonce ← urandom(12)` | Re-derive `master = Argon2id(password, salt, m, t, p)` |
| 5 | `master = Argon2id(NFC(password), salt, m=64 MiB, t=3, p=4)` | `k_enc`, `k_perm` via HKDF |
| 6 | `k_enc = HKDF(master, "umbra/v1/aead")`; `k_perm = HKDF(master, "umbra/v1/perm")` | Read body (keyed slot order if applicable), check body CRC → `PAYLOAD_CORRUPT` on mismatch |
| 7 | `ct = AES-256-GCM(k_enc, nonce, inner, aad = header ‖ crypto block)` | `AES-GCM open`. A bad tag gives `AUTHENTICATION_FAILED` and **no plaintext** |
| 8 | Frame = preamble ‖ body CRC ‖ ct, embedded by the selected algorithm | Decode inner, decompress with a size cap, verify SHA-256 |

## Why each choice

| Choice | Reason |
|---|---|
| Argon2id (RFC 9106, m=64 MiB, t=3, p=4) | Memory-hard, so GPU/ASIC guessing is expensive. The parameters are stored in the header so they can be raised later |
| Random 16-byte salt per embedding | Unique key per stego object; no precomputation |
| AES-256-GCM | AEAD with all-or-nothing decryption and hardware acceleration |
| Random 96-bit nonce | Defence in depth: the key is already unique per embedding |
| Header as AAD | Any change to flags, algorithm code, KDF parameters, salt or nonce makes decryption fail (no downgrade) |
| HKDF key separation | The encryption key and slot-permutation seed are independent; learning one reveals nothing about the other |
| CRC over ciphertext | Distinguishes channel corruption (`PAYLOAD_CORRUPT`) from a wrong password (`AUTHENTICATION_FAILED`) without revealing anything about the plaintext |
| Compress-before-encrypt | Ciphertext is incompressible. Compression is skipped when it does not help |
| Bounded decompression | `zlib.decompressobj().decompress(max_length)` against the declared size, which defeats zip bombs |

## Stealth profile
No magic and no plaintext parameters:
`salt(16) ‖ len_masked(4) ‖ nonce(12) ‖ ct‖tag`, where `len_masked = body_len XOR k_lenmask`.
The Argon2 parameters are fixed by the profile version. Every failure,
including "there is nothing here", returns `NO_PAYLOAD_OR_WRONG_PASSWORD`.
Without the password the whole frame is computationally indistinguishable from
random bits.

## Security limitations
1. **Password strength bounds security.** Argon2id slows guessing (about 0.3–1 s
   per guess on server hardware) but cannot rescue a dictionary word.
2. **No sender authentication or forward secrecy.** Anyone with the password can
   forge a valid stego object.
3. **The marked profile leaks metadata.** Existence (magic), payload length,
   compression flag and KDF parameters are visible.
4. **Length leakage through compression.** Ciphertext length reveals the
   compressed size.
5. **Python memory hygiene is best-effort.** The UTF-8 password buffer is zeroed
   after use, but immutable `str` objects may persist until garbage collection.
6. **Encryption does not hide existence.** Random-looking LSBs are exactly what
   LSB-replacement steganalysis detects.
7. **Server trust.** The platform processes plaintext server-side, so the
   operator must be trusted.
8. **Concurrency limit.** Each Argon2 call reserves 64 MiB. The engine caps
   concurrent derivations per process (default 2) to avoid memory exhaustion.
