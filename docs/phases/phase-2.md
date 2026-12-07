# Phase 2 Report: Cryptography & Secure Payload Management

**Status:** Complete · 2026-12-07 · Design: [crypto-design.md](../algorithms/crypto-design.md)

## Implemented
- Argon2id KDF (RFC 9106: m=64 MiB, t=3, p=4), NFC password normalisation, parameter bounds,
  process-wide concurrency semaphore, best-effort buffer zeroing (`crypto/kdf.py`).
- HKDF-SHA256 key separation: `aead`, `perm`, `lenmask` (`crypto/keys.py`).
- AES-256-GCM with header-as-AAD; all-or-nothing decryption (`crypto/aead.py`).
- zlib compression only when smaller; bounded decompression (`codec/compression.py`).
- Marked + encrypted container (crypto block in header) and **stealth profile** (no plaintext structure,
  masked length, uniform failure code).
- CLI reads passwords from stdin/prompt only (never argv).

## Test results (all pass)
- AES-256-GCM NIST known-answer vector; Argon2id determinism vs reference implementation.
- Wrong password → `AUTHENTICATION_FAILED`, no plaintext in error; header bit-flip with recomputed CRC →
  authentication failure (AAD binding); body corruption → `PAYLOAD_CORRUPT` (distinguished from wrong password).
- Crafted container with m = 4 GiB rejected **before** Argon2 runs.
- Fresh salt/nonce per embedding (two embeddings of the same data differ).
- Stealth: no magic detectable; wrong password and clean image both → `NO_PAYLOAD_OR_WRONG_PASSWORD`;
  monobit proportion of embedded frame within 0.5 ± 0.02.
- zlib bomb (10 MB declared as 100 B) rejected.

## Measured
- Argon2id with RFC parameters: **~73 ms** on this 8-core host (parallelism 4). NFR-PERF-02 assumed 0.3–1.0 s;
  RFC-recommended parameters are kept rather than inflated (parameters are stored per payload and can be raised).

## Known limitations
See crypto-design.md §Security limitations (password strength, no sender authentication, marked-profile metadata,
compression length leak, Python memory hygiene, encryption ≠ undetectability, server trust).
