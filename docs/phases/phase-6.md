# Phase 6 Report: Statistical Steganalysis

**Status:** Complete · 2026-12-07

## Implemented
* **Detectors** (`umbra.analysis.detectors`):
  * Chi-square attack with a sequential p-curve and the length of the equalised prefix.
  * RS analysis with root selection and a saturation rule.
  * Sample pair analysis.
  * Smooth-pair fraction, pair imbalance, LSB-ones fraction and value histogram.
* **Reports** (`umbra.analysis.report`):
  * Per-channel and overall results.
  * Applicability gates and graded verdicts (NO_EVIDENCE · WEAK · MODERATE · STRONG · INCONCLUSIVE), with reasons.
  * Umbra marked-header signature detection, fixed limitations text and input warnings (lossy formats, silence).
  * An LSB-plane image.
* **Comparison:** each verified output from `compare_algorithms` now carries a `detectability` block: the full verdict,
  a *statistical* verdict that ignores the header, RS/SPA rates, chi-square p and whether the signature is present.
  The dashboard's "Detectability: Planned" column is now real data.
* **CLI:** `umbra analyze FILE [--full]`.
* **API (asynchronous):** `POST /api/v1/analysis/image` and `/analysis/audio` (Investigator, Operator).
  * The request returns **202** with a QUEUED operation. Clients poll `GET /operations/{id}`.
  * The suspect file is stored as `SUSPECT`; the LSB plane as an `ANALYSIS_ARTEFACT`.
  * Both submission and completion are audited (`analysis.submit`, `analysis.run`, with verdict and file hash).
  * This is the platform's first Celery task. It receives only the operation ID, is idempotent, and marks the operation
    `INTERNAL_ERROR` on unexpected failure.
* **Web:** a Steganalysis page.
  * Upload: content sniffing, upload, and polling with a progress bar.
  * Results: a verdict card with reasons, a per-channel detector table ("n/a" where a gate fails) and a chi-square
    p-curve with a 0.95 reference line.
  * Charts: a histogram with even/odd shading and hover read-outs.
  * The LSB plane, fetched as a typed blob URL, and a limitations section.
* **Docs:** [algorithms/steganalysis.md](../algorithms/steganalysis.md), with references, gates, verdict rules and a
  reproducible calibration table (`engine/scripts/calibrate_steganalysis.py`).

## Architecture changes
* New Django app `apps.analysis` (services, tasks, views, urls). No new models: analysis results are stored in
  `Operation.result_summary`.
* New settings: `UMBRA_MAX_ANALYSIS_IMAGE_PIXELS` (25 M) and `UMBRA_MAX_ANALYSIS_AUDIO_FRAMES` (30 min at 48 kHz).
* `ChannelResult` gained `smooth_fraction`, `rates_applicable` and `histogram_start`.
* Frontend:
  * `shared/charts.ts`: dependency-free SVG line and histogram charts with hover read-outs.
  * `features/analysis/*`: the Steganalysis page.
  * `VERDICT_UI` is the shared verdict vocabulary, always in words and never colour alone.

## Tests & results
| Suite | Result |
|---|---|
| Engine | **291 passed** by default + 19 statistical/robustness (**310 passed** with `-m "statistical or not statistical"`) · 93 % coverage (detectors 97 %, report 100 %) · ruff + mypy --strict clean |
| Backend | **155 passed** · 93 % coverage (authz matrix 14 endpoints × 6 roles) |
| Frontend | **22 passed**; production build clean |
| E2E | Phase 6 **PASSED** (clean → NO EVIDENCE, full LSB replacement → STRONG, charts and LSB plane rendered, no console errors). Phases 3.5/4/5 regressions **PASSED** |

Notable tests:
* Clean covers estimate within ±0.08. RS and SPA track 20/50/100 % replacement within ±0.1.
* Chi-square catches sequential 100 % embedding (equalised prefix = 1.0) and finds the payload's end at 50 %.
* Blind spots are asserted: matching and QIM give NO_EVIDENCE or WEAK. Loud audio gives INCONCLUSIVE.
* Histogram bins carry the correct value labels. Out-of-window audio samples are excluded, not folded into the
  edge bins.
* API:
  * A clean vs LSB-replaced image gives the expected verdicts.
  * An Umbra stego file gives STRONG with its signature.
  * Audio analysis has no artefact.
  * Wrong media → 415 with no operation created. A truncated PNG → FAILED operation.
  * Results and artefacts are private to their owner. The task signature takes the ID only.
* The real worker path was checked through Nginx (QUEUED → SUCCEEDED in under 3 s).

## Defects found and fixed during the phase
1. Audio produced false STRONG verdicts: RS, SPA and chi-square are meaningless on loud 16-bit audio. Fixed with
   applicability gates and the INCONCLUSIVE verdict.
2. RS picked the wrong root, or had no real root, near 100 % embedding. Fixed with root switching and the saturation
   rule.
3. The audio histogram clipped out-of-window samples into the edge bins, producing spikes. They are now excluded.
4. The "equalised prefix" was cut short by one early dip in the curve and showed "2 %" for a fully embedded image.
   It now requires at least 90 % of the prefix's points above 0.95.
5. Chart y-axis ticks stopped below the maximum, so the top histogram bars were clipped. Found from an E2E screenshot;
   fixed, with a unit test.

## Limitations
* Detects LSB **replacement** only. ±1 matching, DCT/DWT QIM and payloads below about 5 % are generally not detected
  (measured, see calibration).
* Calibration uses synthetic covers. Real-photo false-positive rates are not yet measured; a real cover corpus would
  be needed.
* JPEG-domain steganalysis (for example on DCT coefficients of JPEG files) is not implemented. JPEG input only produces
  a warning.
* Audio estimates are only meaningful for quiet material, and quiet clean tones can score WEAK.
* No cancellation endpoint for queued analyses yet.

## Recommended next phase
Phase 7: ML steganalysis. Train a feature-based classifier (scikit-learn) on a controlled synthetic dataset covering
all eight image algorithms, including those the statistical tests miss. Load the model with hash pinning, publish a
model card with held-out metrics, and report probabilities rather than verdicts.
