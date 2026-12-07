# 07 — Security Architecture & Threat Model

Status: Phase 0 deliverable · Last updated: 2026-12-07

Two distinct security problems live in this project and must not be confused:

1. **Steganographic security**: can a *warden* detect or read hidden payloads?
   This is the subject matter of the platform (research doc §1, §8–§10).
2. **Platform security**: can an attacker compromise the *application*, its
   users, evidence or secrets? This is what this document is mainly about.

---

## 1. Assets

| ID | Asset | Security property |
|---|---|---|
| AS1 | Stego passwords / derived keys | Confidentiality (never stored) |
| AS2 | Plaintext payloads (text, extracted files) | Confidentiality; access control |
| AS3 | Evidence originals | Integrity, availability, provenance |
| AS4 | Analysis results, findings, reports | Integrity, attribution |
| AS5 | Audit log & custody records | Integrity (tamper evidence), non-repudiation |
| AS6 | User accounts & sessions | Authentication integrity |
| AS7 | Service availability (CPU/RAM-heavy media processing) | Availability |
| AS8 | Infrastructure secrets (DB/Redis passwords, `SECRET_KEY`) | Confidentiality |

## 2. Adversaries

| ID | Adversary | Capability |
|---|---|---|
| T1 | Unauthenticated internet attacker | Reaches Nginx; can send arbitrary requests and files |
| T2 | Malicious or curious authenticated user | Valid session with some role; tries to exceed permissions |
| T3 | Malicious file author | Crafts images/audio/video/stego containers to exploit parsers or exhaust resources |
| T4 | Insider with infra access | Reads DB/Redis/volumes/logs; may try to alter evidence or logs |
| T5 | Passive warden (steganalyst) | Has stego objects; knows all algorithms (Kerckhoffs); no password |
| T6 | Supply chain | Compromised dependency or base image |

## 3. Trust boundaries

```
[Browser] ══TLS══> [Nginx] ──> [Django API] ──> [Postgres]
                                    │   └────> [Evidence store]
                                    └─(job id only)─> [Redis] ──> [Celery workers] ──> [ffmpeg subprocess]
```
Boundaries: browser→edge, edge→app, app→broker (no secrets cross), worker→ffmpeg
(untrusted media enters native code), and app→storage.

---

## 4. STRIDE analysis

| # | Threat | STRIDE | Adversary | Mitigation | Phase |
|---|---|---|---|---|---|
| 1 | Credential stuffing / brute force on login | S | T1 | Per-IP+username throttle, account lockout with backoff, Argon2 password hashing, generic error messages | 3.5 |
| 2 | Session theft via XSS | S/I | T1 | HttpOnly+Secure+SameSite=Strict cookies; strict CSP (no inline scripts); Angular auto-escaping; never `bypassSecurityTrust*` on user data | 3.5 |
| 3 | CSRF | T | T1 | Django CSRF with header token; SameSite=Strict | 3.5 |
| 4 | IDOR: accessing other users' operations/files/cases | I/E | T2 | Object-level permission checks in every queryset (`for_user()` managers); UUIDs; authz matrix tests per endpoint × role | 3.5→10 |
| 5 | Privilege escalation via role edits | E | T2 | Only ADMIN edits roles; admins cannot remove the last admin; all role changes audited | 11 |
| 6 | Password exposure in logs, broker, DB, error reports | I | T4 | Sync crypto (no broker), log scrubbing filter + allow-list `details`, `sensitive_post_parameters`, `password` keys rejected in `params`, no request-body logging, tests grepping logs for test passwords | 2/3.5 |
| 7 | Password lingering in memory | I | T4 | Best effort only: Python cannot securely wipe `str`. Keep scope minimal; convert to `bytearray` for KDF and zero it after. **Documented limitation** | 2 |
| 8 | Wrong password leaks partial plaintext | I | T2/T5 | AEAD: GCM tag verified before *any* plaintext is returned (the `cryptography` AESGCM API is all-or-nothing) | 2 |
| 9 | Header/parameter tampering (downgrade, KDF weakening) | T | T3/T5 | Header bound as AAD; decoder parameter bounds | 2 |
| 10 | KDF-parameter DoS via crafted container | D | T3 | Hard bounds on m/t/p (spec §6); Argon2 semaphore; per-user throttle | 2 |
| 11 | Decompression bomb in payload (zlib) | D | T3 | `max_length` decompression, declared size ≤ cap, ratio check | 2/3 |
| 12 | Image decompression bomb (huge dimensions) | D | T3 | Pillow `MAX_IMAGE_PIXELS` set explicitly + `DecompressionBombError` → 422; check dimensions *before* full decode | 1 |
| 13 | Parser exploits in Pillow/libsndfile/FFmpeg | E | T3 | Pinned + promptly updated deps; decoding only in containers with non-root user, read-only root FS, `no-new-privileges`, dropped capabilities, `mem_limit`/`pids_limit`; FFmpeg with `-protocol_whitelist file,pipe`, input as pipe, timeouts | 1/9/12 |
| 14 | FFmpeg SSRF/local file read via crafted playlists (HLS/concat) | I | T3 | Only accept sniffed container types (MKV/MP4/AVI); force `-f` demuxer; protocol whitelist; never pass user-controlled filenames as args | 9 |
| 15 | Path traversal via filenames (upload or extracted `filename` TLV) | T/E | T3 | Storage paths derive only from hashes/UUIDs; filenames sanitised and used only in `Content-Disposition` (RFC 6266 encoded) | 1/3 |
| 16 | Executing or rendering extracted payloads (stored XSS via HTML/SVG payload) | E | T3 | Never execute; serve as `application/octet-stream` + attachment + `nosniff`; previews only for re-encoded raster images; separate download path, optionally a separate origin later | 3 |
| 17 | ZIP bombs in hidden ZIP payloads | D | T3 | Platform never unpacks payload archives (opaque bytes). If archive listing is added later: entry count/size/ratio caps | 3 |
| 18 | Polyglot files (valid PNG + valid ZIP/HTML) | E | T3 | Re-encode previews; downloads never inline; structure detector flags trailing data | 6 |
| 19 | Resource exhaustion via many large uploads / jobs | D | T2 | Nginx body limits, DRF throttles, per-user concurrent-job quota, Celery time/memory limits, queue separation | 3.5/12 |
| 20 | Temp-file leakage (plaintext payloads left on disk) | I | T4 | Per-request `TemporaryDirectory` on tmpfs (RAM-backed, never hits disk), cleaned in `finally`; workers likewise; periodic sweeper as backstop; extracted payloads stored only if user requests download, with short retention | 3 |
| 21 | Evidence tampering on the volume | T | T4 | Content-addressed paths (any change breaks the hash); verification before each analysis/report; read-only mount for workers; custody events | 10 |
| 22 | Audit log rewriting | T/R | T4 | Hash chain + DB trigger + least-privilege DB role; head hash embedded in reports. **Limitation:** a DB superuser can recompute the chain; external anchoring is the only full fix | 10 |
| 23 | Repudiation of actions | R | T2 | Every state-changing action audited with actor, IP, outcome (including DENIED) | 3.5 |
| 24 | Redis/DB exposure | I/T | T1/T4 | Internal Docker network only; Redis `requirepass`; Postgres scram-sha-256; no published ports | 3 |
| 25 | Secrets in repo/images | I | T6/T4 | Env vars + `.env` git-ignored; `.env.example` with placeholders; prod settings refuse defaults; `gitleaks` in CI | 3 |
| 26 | Vulnerable dependencies | E | T6 | Lockfiles (uv/npm), `pip-audit` + `npm audit` in CI, Dependabot, minimal base images | 3/12 |
| 27 | Clickjacking, MIME sniffing, mixed content | T | T1 | `X-Frame-Options: DENY`/CSP `frame-ancestors 'none'`, `nosniff`, HSTS (prod), `Referrer-Policy: no-referrer` | 3 |
| 28 | Misuse for data exfiltration (dual-use) | — | T2 | Auth required, admin-approved accounts, embed operations audited with file hashes, quotas; documented acceptable-use policy | 3.5 |
| 29 | ML model poisoning / tampered model file | T | T4 | Models registered with SHA-256; verified at load; joblib/pickle loaded **only** from the registry's verified files (pickle executes code: never accept uploaded models) | 7 |

---

## 5. Authorisation matrix (initial)

| Capability | Admin | Investigator | Operator | Auditor |
|---|:-:|:-:|:-:|:-:|
| Embed (image/audio/video) | – | – | ✔ | – |
| Extract | – | ✔ | ✔ | – |
| Capacity / compare / benchmark | – | ✔ | ✔ | – |
| Run steganalysis / ML | – | ✔ | ✔ (own files) | – |
| Cases: create / manage own | – | ✔ | – | – |
| Cases: read | – | members | – | ✔ (read-only) |
| Register evidence / findings / reports | – | members | – | – |
| Audit log read + verify | ✔ | – | – | ✔ |
| User & role management | ✔ | – | – | – |
| Settings | ✔ | – | – | – |

Admins are deliberately *not* investigators by default (separation of duties).
One person can hold both roles in a demo. The matrix is enforced in code by
permission classes plus queryset scoping, and **tested exhaustively** by a
parametrised test (every endpoint × every role → expected status).

---

## 6. Cryptographic design summary

| Element | Choice | Rationale |
|---|---|---|
| Cipher | AES-256-GCM (`cryptography.hazmat.primitives.ciphers.aead.AESGCM`) | NIST-standard AEAD, hardware-accelerated, all-or-nothing decryption |
| KDF | Argon2id via `argon2.low_level.hash_secret_raw`, m=64 MiB, t=3, p=4 | RFC 9106 recommended; memory-hard against GPU cracking |
| Salt | 16 random bytes per embedding (`os.urandom`) | Defeats precomputation; unique key per message |
| Nonce | 12 random bytes per embedding | Unique key per message makes reuse a non-issue; random nonce is defence in depth |
| Key separation | HKDF-SHA256 with distinct `info` labels | One password yields independent encryption and position keys |
| AAD | Container header (+ crypto block) | Prevents header tampering/downgrade |
| Password normalisation | Unicode NFC | Cross-platform consistency |
| Randomness | `secrets`/`os.urandom` for all security values; `numpy.random.Generator(PCG64)` seeded from `k_perm` **only** for position permutation (not a security-critical secrecy primitive; the seed itself is secret) | |

### 6.1 Documented limitations of the crypto design
1. **Password strength is the ceiling.** Argon2id slows guessing but cannot save
   weak passwords. The UI shows a strength estimate (zxcvbn) and warns.
2. **No forward secrecy, no sender authentication.** Anyone with the password
   can create valid stego objects. GCM authenticates "knows the password", not
   "is Alice". Public-key modes (X25519 + signatures) are future work.
3. **Metadata leakage in the `marked` profile.** The magic, flags, payload
   length and KDF parameters are visible. Use `stealth` to hide them.
4. **Length leakage via compression.** The ciphertext length reveals the
   compressed size. Low risk here (no attacker-chosen data mixed with secrets,
   so CRIME-style attacks do not apply), but it is noted.
5. **Memory hygiene in Python** is best-effort only (see threat #7).
6. **Encryption does not hide existence.** Steganalysis of LSB statistics works
   equally on encrypted payloads. Encryption actually makes LSB bits look
   *more* uniformly random, which is precisely what chi-square/RS detect.
7. **Server-side processing means the server sees plaintext.** The user must
   trust the platform operator. A fully client-side (WASM) embed is out of
   scope; this is stated in the user guide.

---

## 7. Secure development practices

- Static analysis: `ruff` (incl. `S` bandit rules), `mypy`, `bandit`, ESLint, `npm audit`, `pip-audit`, `gitleaks`.
- Security tests are a first-class suite (`backend/tests/security/`): authz
  matrix, upload fuzz corpus (malformed PNG/BMP/WAV, bombs, polyglots,
  traversal names), log-secret scanning, header assertions.
- Container hardening: non-root UID, read-only root, tmpfs `/tmp`,
  `cap_drop: [ALL]`, `security_opt: [no-new-privileges:true]`, resource limits.
- Phase 12 includes an OWASP ZAP baseline scan against the running stack and a
  written security assessment.
