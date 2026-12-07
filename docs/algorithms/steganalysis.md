# Statistical Steganalysis (Phase 6)

Module: `umbra.analysis` (`detectors.py`, `report.py`) · API: `POST /api/v1/analysis/{image,audio}` ·
CLI: `umbra analyze FILE [--full]`

## Purpose and scope
These tests look for **LSB replacement** (the bit is overwritten) in lossless images and integer PCM WAV.
They report a graded **indication** with reasons and stated limits. They never extract anything and never need a password.
They are not proof. A verdict of "no evidence" does **not** mean a file is clean.

## Detectors
Each detector runs on *sequences*: image channel rows, or audio channels. Adjacent values are neighbours.

| Detector | Reference | What it measures | Output |
|---|---|---|---|
| Chi-square attack | Westfeld & Pfitzmann, IH 1999 | Replacement equalises the counts of each value pair (2k, 2k+1). The χ² test is between the observed even counts and the pair means. | p-value (≈1 ⇒ equalised); sequential curve over 50 growing prefixes; equalised-prefix length |
| RS analysis | Fridrich, Goljan & Du, MM&Sec 2001 | Groups of 4 under mask [0,1,1,0]. Flipping with F₁ and F₋₁ changes the counts of regular and singular groups asymmetrically when LSBs are replaced. | Embedding rate p (bits per value) from the quadratic in R/S counts |
| Sample pair analysis | Dumitrescu, Wu & Wang, IEEE TSP 2003 | Trace sets X, Y and close pairs γ of neighbouring sample pairs | Rate p = 2·β, the smaller root of 2γβ² + 2(2X − n)β + (Y − X) = 0 |

Descriptive statistics are reported alongside: the value histogram (with `histogram_start`), the pair imbalance
mean |h(2k) − h(2k+1)| / (h(2k)+h(2k+1)), the fraction of LSBs equal to 1, and the smooth-pair fraction. Images also get
an LSB-plane PNG (the parity of the channel sum), stored as an `ANALYSIS_ARTEFACT`.

### Numerical details
* RS: the discriminant is clamped at 0. The smaller-|root| solution is used unless it implies a rate below −0.1;
  then the other root is used. **Saturation rule:** if no valid root exists, |R_M − S_M| < 0.01 and
  R₋M − S₋M > 0.05, the rate is reported as 1.0 with `saturated: true`. This is the 100 % embedding pattern, where the
  quadratic degenerates.
* SPA: the discriminant is clamped at 0. Rates are clipped to [0, 1] for display. The unclipped `raw` value is kept.

## Applicability gates
The detectors give noise, not low values, when their assumptions fail. Noise is suppressed, not reported:

| Gate | Condition | Effect |
|---|---|---|
| RS/SPA | smooth-pair fraction ⌊u/2⌋ = ⌊v/2⌋ ≥ **0.02** | otherwise rates shown as "n/a" and ignored |
| Chi-square | mean count per used histogram pair ≥ **50** | otherwise p shown as "n/a" and ignored |

Loud 16-bit audio typically has a smooth-pair fraction of about 0.0008, far below the gate. Its RS/SPA numbers are
meaningless. The verdict is then **INCONCLUSIVE**, never "no evidence".

## Verdict rules (`verdict_from`)
1. RS ≥ 0.25 **and** SPA ≥ 0.25 → STRONG. Both ≥ 0.10 → MODERATE. Either ≥ 0.10, or both ≥ 0.06 → WEAK.
2. Chi-square p > 0.99 raises the level by one (capped at STRONG).
3. A valid Umbra **marked** container header found in the public prefix → STRONG, reported as a format signature.
4. No applicable detector and no signature → INCONCLUSIVE.

The estimated rate is the mean of RS and SPA. It is only shown when the verdict is WEAK or above.

## Calibration (synthetic photo-like covers)
Reproduce with `python engine/scripts/calibrate_steganalysis.py --seeds 8`. Covers are 256×256 RGB: smoothed Gaussian
noise, plus a gradient, plus σ=2 sensor noise. Eight seeds per row. The rate is the fraction of the algorithm's
capacity used; for plain LSB this equals bits per value. Verdicts use the statistical rules only (rule 3 excluded).

| Method | Rate (of capacity) | RS mean ± sd | SPA mean ± sd | Verdicts (of 8) |
|---|---|---|---|---|
| clean cover | 0% | −0.013 ± 0.029 | −0.001 ± 0.038 | no evidence 8 |
| LSB replacement (keyed) | 5% | +0.035 ± 0.033 | +0.046 ± 0.047 | no evidence 6, weak 2 |
| LSB replacement (keyed) | 10% | +0.086 ± 0.035 | +0.100 ± 0.047 | weak 3, moderate 2, no evidence 2, strong 1 |
| LSB replacement (keyed) | 20% | +0.188 ± 0.036 | +0.199 ± 0.046 | moderate 5, strong 3 |
| LSB replacement (keyed) | 50% | +0.489 ± 0.022 | +0.497 ± 0.034 | strong 8 |
| LSB replacement (keyed) | 100% | +0.953 ± 0.049 | +0.961 ± 0.052 | strong 8 |
| LSB matching ±1 | 100% | −0.035 ± 0.028 | −0.015 ± 0.031 | no evidence 7, weak 1 |
| Edge-adaptive LSB | 100% | +0.859 ± 0.054 | +0.911 ± 0.050 | strong 8 |
| DCT QIM | 100% | +0.007 ± 0.032 | +0.011 ± 0.035 | no evidence 6, weak 2 |
| DWT Haar QIM | 100% | −0.018 ± 0.037 | −0.037 ± 0.032 | no evidence 8 |

What this shows:
* Rate estimates track LSB replacement with a standard deviation of about 0.03–0.05. Below about 5 % they cannot be
  told apart from clean covers. From about 20 % upward detection is reliable.
* **Blind spots, by construction:** ±1 matching, DCT and DWT QIM look clean. Edge-adaptive LSB is still *replacement*,
  just in busy regions, so it is detected. The comparison dashboard shows these numbers for every algorithm.
* The covers are synthetic. Real photographs (with demosaicing, compression history or noise reduction) widen the
  clean-cover spread. Treat the thresholds as defaults, not guarantees.

### Audio
* Quiet or low-amplitude passages (smooth-pair fraction about 0.08) are usable. The estimates follow the rate, with wider error
  (tests allow ±0.25). A clean quiet tone can score WEAK, which is an accepted false positive and is documented.
* Loud, noisy 16-bit audio fails the gates, giving INCONCLUSIVE.
* Mostly-zero (silent) audio produces a warning that estimates are unreliable.

## Operational notes
* Analysis runs in a Celery worker (`analysis` queue). The task receives only the operation ID (ADR-003).
  Size caps: 25 MP images (`UMBRA_MAX_ANALYSIS_IMAGE_PIXELS`) and 30 min at 48 kHz audio
  (`UMBRA_MAX_ANALYSIS_AUDIO_FRAMES`).
* Lossy JPEG or WEBP input is accepted with a warning. Re-compression destroys LSB statistics, so these tests do not
  apply.
