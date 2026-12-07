# 09 — Development Roadmap

Status: Phase 0 deliverable · Last updated: 2026-12-07

This follows the brief's phase order with three adjustments (architecture doc §2):

- **Phase 0.5 Foundation** puts the brief's "Step 2: repository structure" and
  "Step 3: infrastructure" into a named, testable phase.
- **Phase 3.5 Vertical Slice** (C7) brings the first end-to-end integration
  forward, so the system is never more than one phase away from a demo.
- **Optional swap of Phases 9 and 10** (C13) is pending your decision.

Every phase ends with a phase report (`docs/phases/phase-N.md`) in the format
required by the brief §8, plus the exit checklist in
[08-testing-strategy.md](08-testing-strategy.md) §5.

---

## Phase overview

| Phase | Name | Key output | Depends on |
|---|---|---|---|
| 0 | Research & blueprint | This document set | — |
| 0.5 | Foundation | Repo skeleton, engine package scaffold, Docker Compose (Postgres, Redis, Django, Celery, Angular dev, Nginx), CI, lint/type/test tooling, ADRs | 0 |
| 1 | Core image engine | Sequential LSB, container v1 (marked, plaintext), capacity, PSNR/MSE, CLI, tests | 0.5 |
| 2 | Cryptography | Compression, Argon2id, AES-GCM, marked+encrypted, stealth profile, crypto docs | 1 |
| 3 | File-in-image | InnerPayload TLV for files, SHA-256 verification, size/capacity checks, safe filename handling | 2 |
| **3.5** | **Vertical slice** | Auth, StoredFile, Operation, basic audit, embed/extract/capacity API + Angular screens, E2E test | 3 |
| 4 | Advanced image algorithms | Random/adaptive/matching/k-bit LSB, DCT-QIM, DWT; SSIM, diff maps; benchmark API + comparison dashboard | 3.5 |
| 5 | Audio | WAV LSB (silence-aware), metrics, waveform UI; echo hiding (stretch) | 4 |
| 6 | Image steganalysis | Histograms, LSB plane, chi-square, RS, SPA, correlation, structure checks, compare, verdict rules, calibration | 4 (needs algorithms to test against) |
| 7 | ML steganalysis | Dataset generator, SPAM/SRM-lite, RF/SVM/LR, evaluation, model registry, model cards; CNN experiment | 6 |
| 8 | Error resilience | RS/Hamming/interleaving, container v2 header protection, robustness matrix | 4 (can run parallel to 6–7) |
| 9 ⇄ 10 | Video **or** Forensics first | See decision below | |
| 9 | Video | FFmpeg pipeline, FFV1 lossless, frame distribution, metrics, lossy failure documentation | 8 |
| 10 | Forensics & evidence | Cases, evidence registry, custody, findings, hash-chained audit, PDF/JSON reports | 6 |
| 11 | Full application polish | Dashboard, all module UIs complete, settings, user admin, UX pass | all prior |
| 12 | Testing, security, performance | Full security suite, ZAP, Locust, security assessment doc | 11 |
| 13 | Deployment & demo | Prod compose, docs, demo dataset + scripted scenarios, sample reports | 12 |

---

## Phase details & completion criteria

### Phase 0.5: Foundation
**Deliverables**
- `git init`, `.gitignore`, `.editorconfig`, conventional commits, branch policy.
- `engine/` with `pyproject.toml` (uv), empty `umbra` package, pytest/hypothesis/mypy/ruff configured.
- `backend/` Django 5 project, split settings, custom `User` model **before the first migration**, DRF, drf-spectacular, Celery wiring, `/healthz` `/readyz`.
- `frontend/` Angular workspace (generated inside a Node container, since the host has no Node), shell layout, design tokens, API proxy.
- `docker-compose.yml`: nginx, api, worker, postgres, redis, frontend-dev; healthchecks; internal network; `.env.example`.
- `Makefile` targets; GitHub Actions running lint + type + tests for engine and backend, and frontend build.
- ADR-001 … ADR-010 written from architecture §10.

**Done when:** `make up` starts all services healthy on a clean machine; `make test` passes (placeholder smoke tests only); CI green; `/readyz` reports DB+Redis OK; Angular shell is reachable through Nginx.

### Phase 1: Core image steganography engine
**Deliverables:** `core.bits`, `core.container` (marked v1, no crypto), `core.errors`, `image.io` (safe load: PNG/BMP, mode normalisation, bomb limits), `image.algorithms.lsb_sequential`, `CapacityReport`, `metrics.image` (MSE, PSNR), CLI `umbra capacity|embed|extract`, golden vectors, algorithm doc.
**Done when:** FR-CORE-01..05, FR-IMG-01..06 traced to tests; hypothesis round-trip passes across RGB/RGBA/L/odd sizes; corrupted, truncated and absent payloads give the right error codes; original file bytes are unchanged after embed (hash assertion); PSNR at full capacity ≈ 51 dB (sanity check against theory).

### Phase 2: Cryptography & secure payload management
**Deliverables:** `codec.compression`, `crypto.kdf/aead/keys`, container crypto block, stealth profile, parameter bounds, crypto design doc (from security doc §6, expanded).
**Done when:** FR-CRY-01..06 tested; RFC 9106 Argon2 test vector and AES-GCM KATs pass; wrong password → `AUTHENTICATION_FAILED` with no plaintext; flipping any header bit → failure; crafted container with m=4 GiB is rejected *before* allocation; stealth stream passes a basic randomness check (monobit/runs) and is not distinguishable by the header detector.

### Phase 3: File-in-image
**Deliverables:** TLV metadata, file payload path, SHA-256 verification, filename sanitiser, payload type policy (by magic), "visual bit-plane" demo mode for image-in-image (FR-IMG-08).
**Done when:** PDFs, ZIPs, PNGs and text files round-trip with verified hashes; the traversal/NUL/RTL filename corpus is sanitised; a zlib bomb is rejected; extracted bytes are never interpreted.

### Phase 3.5: Vertical slice
**Deliverables:** `accounts` (session auth, lockout), `media_store` (upload sniffing, content-addressed storage, safe downloads), `operations` (capacity/embed/extract sync services), basic `audit`, `/algorithms`, Angular login, dashboard shell, Image Stego screen (dropzone, capacity meter, embed, download), Extract screen, "Planned" badges for every other module.
**Done when:** Playwright E2E passes the flow *login → upload cover → see capacity → embed encrypted text → download → upload stego → extract with the right password → wrong password fails cleanly*; the authz matrix test covers all slice endpoints; a log scan finds no test passwords; the upload malicious corpus is rejected with problem+json.

### Phase 4: Advanced image algorithms
**Done when:** every algorithm passes round-trip property tests (lossless) and has a completed algorithm doc; the benchmark produces a comparison table on ≥ 20 covers × 5 rates; SSIM/PSNR verified against scikit-image reference values; DCT/DWT robustness is *measured* (JPEG Q95/75) and recorded, not assumed; the comparison dashboard shows real benchmark output.

### Phase 5: Audio
**Done when:** PCM 8/16/24-bit mono/stereo round-trip; measured SNR at full rate is within 0.5 dB of the prediction `10·log10(P_signal / 0.5)` (LSB replacement of random bits adds noise of variance 0.5 LSB²); silence-aware mode leaves digital-silence runs untouched; waveform/difference view in the UI.

### Phase 6: Image steganalysis
**Done when:** each detector has unit tests on constructed cases plus statistical validation on a natural-image corpus; RS/SPA rate-estimation mean absolute error is documented per rate; the clean-cover false-positive rate at chosen thresholds is documented; verdict rules v1.0 are written; the analysis UI shows histograms, LSB plane, chi-square curve and per-detector evidence and limitations; the Phase 1 sequential-LSB demo image is correctly flagged STRONG_EVIDENCE with a located payload extent.

### Phase 7: ML steganalysis
**Done when:** the dataset manifest is reproducible from a seed; group split verified (no source overlap, asserted in tests); RF/SVM/LR evaluated with full metrics per algorithm and rate; the model card is published; the inference API returns probabilities plus model version; cross-source evaluation (cover-source mismatch) is reported. The CNN result is documented even if it underperforms.

### Phase 8: Error resilience
**Done when:** RS corrects up to its designed capacity (property-tested with injected errors); container v2 header survives N bit flips; the robustness matrix (algorithm × {noise σ, resize, crop, PNG→BMP, JPEG Q95/90/75/50}) is produced and published; recovery outcomes are reported in three states.

### Phase 9: Video
**Done when:** FFV1/MKV round-trip is bit-exact; frame loss is detected via sequence headers; H.264 re-encode failure is demonstrated and documented; processing-time and capacity metrics are recorded; jobs run async with no secrets on the broker (pre-sealed container pattern verified by inspecting Redis in a test).

### Phase 10: Forensics & evidence management
**Done when:** evidence registration → analysis → findings → PDF report works end to end; integrity mismatch (bytes altered on the volume) is detected and blocks reporting; audit chain verification detects a manually altered row (with the trigger disabled in the test); the report contains all ten required sections and the audit head hash; facts, interpretations and automated results are visually distinct.

### Phase 11: Full application
**Done when:** all fifteen modules exist; modules not built are clearly labelled; the dashboard draws only on real aggregates; an accessibility audit (axe) shows no critical issues; the UX review against the "serious analysis product" brief is complete.

### Phase 12: Testing, security & performance
**Done when:** security assessment document written (threat model re-validated, test evidence, residual risks); ZAP baseline has no high findings; Locust results meet the NFR budgets or deviations are documented; memory profile recorded for large images, audio and video.

### Phase 13: Deployment & demonstration
**Done when:** a fresh clone plus `cp .env.example .env` plus `make demo` gives a running stack with seeded demo users, sample covers, known stego files and a demo case; the installation guide, user guide and demo script are complete; a 10-minute scripted demo covers the brief's "Final Vision" steps 1–10.

---

## Decision needed: Phases 9 and 10 order

- **Option A (brief's order):** Video (9) then Forensics (10).
- **Option B (recommended):** Forensics (10) then Video (9). The investigation
  lifecycle (evidence → analysis → report), which hiring teams in forensics
  care most about, is complete earlier. Video is then an extension of an
  already-demoable product, and its risk (FFmpeg complexity, lossy-codec
  limits) no longer threatens the core demo.
