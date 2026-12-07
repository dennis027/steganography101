# 08 — Testing Strategy

Status: Phase 0 deliverable · Last updated: 2026-12-07

Steganography code has an unusual testing profile. Round-trips must be
**bit-exact**, but steganalysis is **statistical**, so "correct" means
"correct with known error rates on known data". The strategy below treats these
differently.

---

## 1. Test pyramid by component

| Layer | Tooling | What | Gate |
|---|---|---|---|
| Engine unit | pytest | Bit packing, container encode/decode, each algorithm, metrics formulas, error paths | ≥ 90% line coverage, `mypy --strict` |
| Engine property-based | **hypothesis** | `extract(embed(cover, p)) == p` for random covers (shapes, modes), payloads (0…capacity bytes), passwords, algorithms; `capacity` never over-promises | 100% pass, ≥ 200 examples/property in CI |
| Golden vectors | pytest + committed fixtures | Fixed cover + payload + injected salt/nonce → exact frame bytes and stego pixel hash; crypto known-answer tests for AES-GCM (NIST CAVP subset) and Argon2 (RFC 9106 test vector) | Any change = deliberate version bump |
| Statistical validation | pytest marked `statistical` (nightly) | Detectors on a generated corpus: cover vs stego at rates {0, 0.05, 0.1, 0.25, 0.5, 1.0} → ROC-AUC, rate-estimation error (RS/SPA), false-positive rate on clean covers | Thresholds documented; regressions fail the nightly run |
| Robustness matrix | pytest marked `robustness` (nightly) | Algorithm × transformation × strength → BER, recovered? | Results exported to `docs/results/robustness.md`; no pass/fail on "survival", but crashes fail |
| Backend API | pytest-django + DRF APIClient | Endpoint behaviour, serializers, problem+json errors, async job flow (Celery `task_always_eager` in unit tests; real worker in integration) | ≥ 80% coverage |
| Security | pytest (`tests/security`) | Authz matrix, malicious uploads, secrets-in-logs scan, headers, throttles, path traversal, bombs | 100% pass; required for every phase from 3.5 |
| Frontend unit | Angular test runner (Jest or Vitest, as current CLI default supports) | Services, pipes, components with logic (capacity meter maths, upload validation) | Key logic covered |
| End-to-end | **Playwright** against docker-compose stack | Demo scenarios: login → embed → download → analyse → extract → report | Green before each phase sign-off from 3.5 |
| Performance | pytest-benchmark (engine), Locust (API) | NFR-PERF-01..04, memory via `tracemalloc`/container stats | Tracked over time; budgets in NFRs |
| Static/security scanning | ruff, bandit, pip-audit, npm audit, gitleaks, ZAP baseline (Phase 12) | | CI fails on high-severity findings |

---

## 2. Test data strategy

- **No large binaries in git.** Fixtures are generated deterministically in
  tests (NumPy RNG with fixed seed: gradients, noise, smooth synthetic
  "natural-like" images via filtered noise) plus a handful of tiny committed
  PNG/WAV files for format edge cases (palette, RGBA, 16-bit, grayscale,
  1×1, odd sizes).
- **Natural images matter for steganalysis.** Synthetic images have unnatural
  LSB statistics. Statistical tests use a downloaded public-domain or
  research-licensed set (scripted in `ml/scripts/download_datasets.py`,
  checksummed, cached in a Docker volume). CI uses a small cached subset.
- **Malicious corpus** (`backend/tests/security/corpus/`): generated at test
  time where possible (decompression bombs from tiny headers, polyglots,
  truncated files, bad chunk CRCs, absurd dimensions, crafted containers with
  extreme KDF parameters, filename TLVs with `../`, NUL, RTL override).

---

## 3. Requirement traceability

Tests carry `@pytest.mark.req("FR-…")`. A small script produces a
requirement→test matrix for each phase report, and the phase cannot close with
an uncovered **M** requirement.

---

## 4. Statistical test design (steganalysis)

For each detector and each embedding algorithm:
1. Corpus: N ≥ 200 covers in CI (≥ 1 000 nightly), each embedded at each rate
   with random payloads. Covers and stegos are paired by source.
2. Metrics: ROC-AUC (cover vs stego per rate), TPR at a fixed FPR (e.g. 5%),
   mean absolute rate-estimation error (RS/SPA), and FPR on clean covers at the
   chosen thresholds.
3. Expected outcomes are written **before** running. Example: chi-square AUC
   ≈ 1.0 for sequential LSB at 0.5 bpc; near chance for LSB matching. A
   detector that "works too well" on LSB matching is investigated as a likely
   bug or leakage.
4. Results feed both the verdict rule calibration (FR-SA-13) and the docs.

---

## 5. Phase exit checklist (applies to every phase)

- [ ] All **M** requirements of the phase implemented and traced to tests
- [ ] Unit + property + golden tests green; coverage gates met
- [ ] Security suite green (from Phase 3.5)
- [ ] E2E scenario for the phase green (from Phase 3.5)
- [ ] Algorithm docs written (template from NFR-MAINT-03) where relevant
- [ ] Known limitations recorded
- [ ] Phase report written in `docs/phases/phase-N.md`
- [ ] Commits clean; CI green on the main branch
