# 02 — Requirements Specification

Status: Phase 0 deliverable · Last updated: 2026-12-07

Requirement IDs are stable and are referenced by tests (`@pytest.mark.req("FR-IMG-03")`)
and by phase completion criteria in [09-roadmap.md](09-roadmap.md).

Priority: **M** = must (phase cannot complete without it), **S** = should,
**C** = could (stretch). "Phase" is where the requirement is first delivered.

---

## 1. Actors and roles

| Role | Purpose | Typical permissions |
|---|---|---|
| **Administrator** | Operates the platform | Manage users/roles, settings, view all audit logs; *no* implicit access to case contents unless also an Investigator |
| **Investigator** | Forensic analyst | Create cases, register evidence, run steganalysis/ML, record findings, generate reports |
| **Operator** | Uses steganography tools | Embed/extract operations, capacity checks, algorithm comparison; own operations only |
| **Auditor** | Oversight | Read-only access to audit log, chain-of-custody records and reports; cannot alter anything |

A user may hold several roles. Every endpoint is deny-by-default and is checked
against the authorisation matrix in [07-security-architecture-and-threat-model.md](07-security-architecture-and-threat-model.md).

---

## 2. Functional requirements

### 2.1 Payload container & core engine (FR-CORE)
| ID | Requirement | Pri | Phase |
|---|---|---|---|
| FR-CORE-01 | Serialise payloads into a versioned binary container (magic, version, flags, lengths, checksums) per [04-payload-container-spec.md](04-payload-container-spec.md) | M | 1 |
| FR-CORE-02 | Reject containers with unknown version, inconsistent lengths, or checksum mismatch with a specific error code (never a generic crash) | M | 1 |
| FR-CORE-03 | All algorithms implement a common `EmbeddingAlgorithm` interface (`capacity`, `embed`, `extract`) and are registered by stable ID | M | 1 |
| FR-CORE-04 | Engine is a pure Python package with no Django dependency, usable from CLI, tests, Celery and Django | M | 1 |
| FR-CORE-05 | Provide a CLI (`umbra embed/extract/capacity/analyze`) over the engine for testing and demos | S | 1 |

### 2.2 Image steganography (FR-IMG)
| ID | Requirement | Pri | Phase |
|---|---|---|---|
| FR-IMG-01 | Accept PNG and BMP covers (8-bit per channel, RGB/RGBA/L); validate by content, not extension | M | 1 |
| FR-IMG-02 | Embed UTF-8 text with sequential LSB replacement in RGB channels (alpha untouched) | M | 1 |
| FR-IMG-03 | Output a new PNG stego image; never modify the original cover | M | 1 |
| FR-IMG-04 | Extract and validate payload; return distinct results for *no payload found*, *corrupted payload*, *unsupported version*, *encrypted (password required)* | M | 1 |
| FR-IMG-05 | Report capacity: width, height, channels used, theoretical bits, overhead, usable bytes, utilisation % for a given payload | M | 1 |
| FR-IMG-06 | Indexed/palette images: convert to RGB with explicit warning, or reject (configurable). 16-bit images: reject with clear message in Phase 1 | M | 1 |
| FR-IMG-07 | Hide a file (any permitted type) inside an image, with original filename (sanitised), size and SHA-256 in payload metadata | M | 3 |
| FR-IMG-08 | Hide an image inside an image (as a file payload, plus optional bit-plane "visual" mode for demonstration) | S | 3 |
| FR-IMG-09 | Pseudorandom LSB (key-seeded permutation) | M | 4 |
| FR-IMG-10 | Adaptive LSB (texture-selected positions computed on 7 MSBs) and LSB matching (±1) | M | 4 |
| FR-IMG-11 | DCT-QIM embedding in luminance 8×8 block mid-frequency coefficients, lossless output | M | 4 |
| FR-IMG-12 | DWT embedding (integer lifting LSB and/or float DWT-QIM) | M | 4 |
| FR-IMG-13 | JPEG-native coefficient embedding (JSteg/F5-like) | C | 4+ |
| FR-IMG-14 | k-bit LSB (k = 1..4) for capacity/quality trade-off demonstration | S | 4 |

### 2.3 Cryptography & payload processing (FR-CRY)
| ID | Requirement | Pri | Phase |
|---|---|---|---|
| FR-CRY-01 | Optional compression (zlib) applied only if it reduces size; flag recorded in container | M | 2 |
| FR-CRY-02 | Key derivation with Argon2id, random 16-byte salt per embedding, parameters stored in container | M | 2 |
| FR-CRY-03 | AES-256-GCM encryption with random 96-bit nonce per embedding; container header bound as AAD | M | 2 |
| FR-CRY-04 | Wrong password or tampering ⇒ authentication failure, **zero plaintext bytes released** | M | 2 |
| FR-CRY-05 | Decoder enforces upper bounds on KDF parameters read from untrusted containers (DoS protection) | M | 2 |
| FR-CRY-06 | "Stealth" profile: no plaintext magic; entire embedded stream indistinguishable from random without the password | S | 2 |
| FR-CRY-07 | Key separation: encryption key and position-permutation seed derived independently (HKDF) from the Argon2 output | M | 4 |

### 2.4 Error resilience (FR-ECC)
| ID | Requirement | Pri | Phase |
|---|---|---|---|
| FR-ECC-01 | Reed–Solomon outer code with configurable redundancy, applied after encryption | M | 8 |
| FR-ECC-02 | Hamming(7,4) option for educational comparison | S | 8 |
| FR-ECC-03 | Bit interleaving so burst errors (crops, local edits) spread across codewords | S | 8 |
| FR-ECC-04 | Robustness test harness: apply transformations (noise, resize, crop, format conversion, JPEG Q∈{95,90,75,50}) and record bit-error rate + recovery per algorithm | M | 8 |
| FR-ECC-05 | Report recovery outcome honestly: *recovered*, *recovered with corrections (n symbols)*, *unrecoverable* | M | 8 |

### 2.5 Audio (FR-AUD)
| ID | Requirement | Pri | Phase |
|---|---|---|---|
| FR-AUD-01 | Accept PCM WAV 8/16/24-bit, mono/stereo; extract metadata (rate, channels, bit depth, duration, frames) | M | 5 |
| FR-AUD-02 | LSB embed/extract with optional encryption, silence-aware sample selection | M | 5 |
| FR-AUD-03 | Capacity calculation and metrics: SNR, segmental SNR, MSE, extraction accuracy | M | 5 |
| FR-AUD-04 | Waveform and difference-signal data for visualisation | S | 5 |
| FR-AUD-05 | Echo hiding as second technique | C | 5 |
| FR-AUD-06 | Audio steganalysis: chi-square / SPA on samples, LSB statistics | S | 6 |

### 2.6 Video (FR-VID)
| ID | Requirement | Pri | Phase |
|---|---|---|---|
| FR-VID-01 | Decode video to frames via FFmpeg with pinned pixel format; record container/codec metadata | M | 9 |
| FR-VID-02 | Key-seeded frame selection; distribute payload across frames with per-frame sequence headers | M | 9 |
| FR-VID-03 | Re-encode losslessly (FFV1/MKV); verify bit-exact recovery | M | 9 |
| FR-VID-04 | Measure per-frame PSNR/SSIM, capacity, processing time; test survival under lossy H.264 (expected: fails, documented) | M | 9 |
| FR-VID-05 | Frame preview thumbnails for UI | S | 9 |

### 2.7 Quality metrics & comparison (FR-MET)
| ID | Requirement | Pri | Phase |
|---|---|---|---|
| FR-MET-01 | MSE, PSNR, SSIM between cover and stego | M | 4 (MSE/PSNR from 1) |
| FR-MET-02 | Difference map (amplified \|cover − stego\|) and changed-pixel count | M | 4 |
| FR-MET-03 | Algorithm comparison over a shared cover set and payload grid: capacity, PSNR, SSIM, time, detectability score, robustness | M | 4 (detectability column after 6) |

### 2.8 Steganalysis (FR-SA)
| ID | Requirement | Pri | Phase |
|---|---|---|---|
| FR-SA-01 | Per-channel histograms and LSB-plane bitmap rendering | M | 6 |
| FR-SA-02 | LSB distribution statistics (ratio of 1s, runs test, entropy) per channel and per region | M | 6 |
| FR-SA-03 | Chi-square attack, whole image and sequential-prefix curve | M | 6 |
| FR-SA-04 | RS analysis with estimated embedding rate per channel | M | 6 |
| FR-SA-05 | Sample Pair Analysis with estimated embedding rate per channel | M | 6 |
| FR-SA-06 | Neighbour-pixel correlation and entropy metrics | M | 6 |
| FR-SA-07 | Block-wise local analysis producing a heatmap of suspicious regions | S | 6 |
| FR-SA-08 | Container-level checks: trailing data after EOF/IEND, unusual chunks, metadata anomalies | M | 6 |
| FR-SA-09 | Platform-signature check: detect this platform's own *marked* container (and report it as a fact, not a statistical inference) | S | 6 |
| FR-SA-10 | Comparison mode: original vs suspect (diff statistics, changed-bit map, LSB-only vs larger changes) | M | 6 |
| FR-SA-11 | Each detector reports statistic, threshold, indicator level, evidence text, limitations | M | 6 |
| FR-SA-12 | Aggregate verdict ∈ {NO_SIGNIFICANT_INDICATORS, SUSPICIOUS, STRONG_EVIDENCE(pattern), INCONCLUSIVE} via a documented, versioned rule set | M | 6 |
| FR-SA-13 | Thresholds calibrated on a clean reference set; calibration data and false-positive rate documented | M | 6 |

### 2.9 Machine learning (FR-ML)
| ID | Requirement | Pri | Phase |
|---|---|---|---|
| FR-ML-01 | Reproducible dataset generator: covers × algorithms × payload rates, with manifest (source ID, algorithm, rate, seed, hash) | M | 7 |
| FR-ML-02 | Group split by source image (no cover/stego pair across splits) | M | 7 |
| FR-ML-03 | Feature extractors: SPAM-686, reduced SRM subset, simple LSB statistics | M | 7 |
| FR-ML-04 | Classifiers: Random Forest, SVM, logistic regression; hyperparameter search with group CV | M | 7 |
| FR-ML-05 | Evaluation: accuracy, precision, recall, F1, ROC-AUC, confusion matrix, per-algorithm and per-rate breakdown | M | 7 |
| FR-ML-06 | Model registry with model card (training data, metrics, intended use, limitations); inference via API | M | 7 |
| FR-ML-07 | Compact CNN experiment (PyTorch, CPU-feasible) with documented results | C | 7 |

### 2.10 Forensics & evidence management (FR-FOR)
| ID | Requirement | Pri | Phase |
|---|---|---|---|
| FR-FOR-01 | Register evidence: unique evidence number, SHA-256 (+ MD5 for interoperability only), size, detected type, media properties, uploader, timestamp, source description | M | 10 (hashing from 1) |
| FR-FOR-02 | Write-once, content-addressed storage of originals; all processing on copies | M | 10 |
| FR-FOR-03 | Integrity verification on demand and before every analysis/report (recompute hash vs registered) | M | 10 |
| FR-FOR-04 | Chain-of-custody log per evidence item (registered, accessed, analysed, exported, verified) | M | 10 |
| FR-FOR-05 | Case management: cases, assigned investigators, status, linked evidence | M | 10 |
| FR-FOR-06 | Findings typed as OBSERVED_FACT, ANALYST_INTERPRETATION or AUTOMATED_RESULT | M | 10 |
| FR-FOR-07 | Report generation (PDF + JSON) with the 10 sections listed in the brief; report itself hashed and recorded | M | 10 |
| FR-FOR-08 | Tamper-evident audit log (hash chain) with verification endpoint | M | 10 (basic audit from 11-integration slice) |
| FR-FOR-09 | Derived artefacts (stego outputs, extracted payloads, charts) linked to their parent evidence | S | 10 |

### 2.11 Web application (FR-WEB)
| ID | Requirement | Pri | Phase |
|---|---|---|---|
| FR-WEB-01 | Session login/logout, password change, account lockout | M | 3.5 slice → 11 |
| FR-WEB-02 | Role-based navigation; unavailable features shown as "Planned", never as fake working buttons | M | 11 |
| FR-WEB-03 | Drag-and-drop upload with client-side size/type pre-checks (server remains authoritative) | M | 11 |
| FR-WEB-04 | Capacity meter, before/after slider, difference map, RGB histograms, LSB plane viewer, chi-square curve | M | 11 |
| FR-WEB-05 | Async job progress (polling first; SSE/WebSocket only if justified) | M | 11 |
| FR-WEB-06 | Audio waveform view, video frame previews | S | 11 |
| FR-WEB-07 | Dashboard statistics (see brief §Dashboard) from real data only | M | 11 |
| FR-WEB-08 | Report preview and download | M | 11 |
| FR-WEB-09 | Audit log viewer with filters and chain-verification status | M | 11 |

---

## 3. Non-functional requirements

| ID | Category | Requirement | Measure / target |
|---|---|---|---|
| NFR-SEC-01 | Security | OWASP ASVS L2 controls for auth, session, access control, input validation | Checklist in Phase 12 |
| NFR-SEC-02 | Security | Passwords/keys never logged, never persisted, never placed on the Celery broker | Log-scrubbing tests; code review |
| NFR-SEC-03 | Security | All uploads validated by magic bytes + full decode under resource limits | Fuzz/malicious-file test suite |
| NFR-SEC-04 | Security | Extracted payloads never executed, never rendered inline; served as `application/octet-stream` + `Content-Disposition: attachment` | Integration test |
| NFR-SEC-05 | Security | Secrets only from environment; no defaults in production settings | Startup check fails without them |
| NFR-PERF-01 | Performance | Embed/extract (no KDF) of 1 KB into 1920×1080 PNG | < 1 s p95 on dev hardware |
| NFR-PERF-02 | Performance | Argon2id KDF cost | 0.3–1.0 s, 64 MiB; concurrency-limited |
| NFR-PERF-03 | Performance | Full statistical steganalysis of 12 MP image | < 30 s in worker; API never blocks on it |
| NFR-PERF-04 | Performance | Upload limits: images ≤ 50 MP / 40 MB, audio ≤ 200 MB, video ≤ 1 GB (configurable) | Enforced at Nginx + Django + decoder |
| NFR-REL-01 | Reliability | Embed→extract round-trip is bit-exact for all lossless algorithms | Property-based tests, 100% pass |
| NFR-REL-02 | Reliability | Background jobs idempotent and retry-safe; failures recorded with error codes | Task tests |
| NFR-MAINT-01 | Maintainability | Engine: type-checked (`mypy --strict` on engine), lint (`ruff`), ≥ 90% line coverage | CI gate |
| NFR-MAINT-02 | Maintainability | Backend ≥ 80% coverage; frontend unit tests on services/components with logic | CI gate |
| NFR-MAINT-03 | Maintainability | Every algorithm documented: math, embed, extract, capacity, distortion, cost, robustness, limitations | Doc template |
| NFR-PORT-01 | Portability | Whole stack runs with `docker compose up`; host needs only Docker | Verified on clean machine |
| NFR-OBS-01 | Observability | Structured JSON logs with request ID / task ID correlation | Log format test |
| NFR-FOR-01 | Forensic soundness | Originals bit-identical from registration to report; every access logged | Integrity re-verification tests |
| NFR-HON-01 | Honesty | All automated outputs labelled with method, confidence and limitations; no claim of certainty | Report/UI review checklist |
| NFR-UX-01 | Usability | Keyboard accessible, WCAG 2.1 AA contrast in the dark theme | Lighthouse/axe audit |

---

## 4. Explicitly out of scope

- Breaking third-party steganography tools' encryption or brute-forcing
  passwords. Steganalysis detects; it does not crack.
- Legally certified forensic tooling. The platform follows forensic *practices*
  (hashing, custody, audit), but it is not a validated tool in the sense of
  ISO/IEC 17025 accreditation, and reports say so.
- Multi-tenant SaaS hardening (tenant isolation, billing).
- Real-time streaming media.
- Lossy-codec-robust video steganography (researched and documented only).

---

## 5. Acceptance principles

1. A feature is "done" only when it has tests, documentation and honest
   limitation notes.
2. Every phase ends with the report template from the brief (§8).
3. UI elements for unimplemented features are labelled **Planned**.
