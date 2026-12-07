# Phase 7 Report: ML Steganalysis

**Status:** Complete · 2026-12-07

## Implemented
* **Features** (`umbra.ml.features`, 113 values per image):
  * First-order SPAM (T = 3, straight and diagonal; 98)
  * LSB statistics from Phase 6 (5)
  * Histogram shape: aligned-group flatness, HCF-COM and Ker-calibrated HCF-COM of the value and adjacency
    histograms (6)
  * Targeted QIM-lattice concentration for Umbra's DCT Δ=16 and Haar Δ=6 coefficients, with untouched control
    coefficients (4)
* **Model:** gradient-boosted trees (scikit-learn `HistGradientBoostingClassifier`), Platt-calibrated, with the
  operating threshold chosen for 5 % false positives on out-of-fold training predictions.
  * Exported tree by tree to **plain JSON**; inference is NumPy (`umbra.ml.model`). scikit-learn is needed only to
    train.
* **Supply-chain controls:**
  * The model file's SHA-256 is pinned in code and checked *before* parsing.
  * The structure is then validated: forward-only children (so traversal terminates), feature indices in range,
    finite values.
  * Git treats the model file as binary, so line-ending conversion cannot change the pinned bytes.
* **Explanations:** tree path attribution (Saabas) per feature group and for the top individual features, in calibrated
  log-odds. A unit test checks that the attributions add up to the score.
* **Training pipeline** (`engine/scripts/train_ml_model.py`):
  * Seeded synthetic covers in three families (photo-like, textured, cartoon-like), each paired with a stego twin
    from a random algorithm at 10–100 % of capacity.
  * Split 70/30 by cover. Model family and threshold are chosen on the training split only; the held-out split is
    used once.
* **Model card:** [docs/ml/model-card-umbra-steg-hgb-v1.md](../ml/model-card-umbra-steg-hgb-v1.md), generated from the
  shipped file's metadata.
* **CLI:** `umbra classify FILE [--model ID]`.
* **API:**
  * `GET /api/v1/ml/models` returns model cards (metadata only, no weights).
  * `POST /api/v1/ml/classify` (Investigator) returns 202 with an `ML_CLASSIFY` operation and runs a Celery task on
    the `ml` queue, which receives the ID only.
  * Audited as `ml.submit` and `ml.classify` (with model hash and label).
  * A tampered model fails the job with `MODEL_INTEGRITY`.
* **Web:** ML Analysis page (Investigator).
  * Model panel: pinned-hash badge, held-out AUC and the error rates at the threshold.
  * Result: probability gauge with a threshold marker, and a plain-language interpretation that states the relevant
    error rate.
  * Diverging contribution bars and the top features.
  * Model-card tables (detection by algorithm and rate, calibration) and the limitations.

## Results (held-out, 1,200 synthetic images)
| AUC | Accuracy | False positives | Detection | Brier |
|---|---|---|---|---|
| 0.819 | 76.3 % | 3.2 % | 55.8 % | 0.162 |

By algorithm: DWT QIM 96 %, sequential and keyed LSB about 85 %, DCT QIM 80 %, edge-adaptive 71 %, 3-bit OPAP 20 %,
2-bit OPAP 13 % and **±1 matching 3 %**, which is no better than the false-positive rate. Calibration bins agree to
within about 10 points (see the model card).

### How the model was chosen
Five-fold cross-validation grouped by cover, on the training split only:

| Model | AUC | False positives at 0.5 |
|---|---|---|
| Logistic regression | 0.786 | 18 % |
| MLP | 0.781 | 16 % |
| Gradient-boosted trees | **0.825** | 15 % |

The trees were chosen. The first model, before the histogram-shape features, reached AUC 0.77 with 20 % false
positives.

## Architecture changes
* New engine package `umbra.ml` (features, model). Model JSON ships as package data.
* New Django app `apps.ml_registry` (services, tasks, views). Error map: `MODEL_INTEGRITY` → 500,
  `UNKNOWN_MODEL` → 404.
* Frontend: `core/poll.ts` (shared operation polling, now also used by Steganalysis) and `features/ml/*`.

## Tests & results
| Suite | Result |
|---|---|
| Engine | **304 passed** by default; **323** with statistical and robustness tests · 93 % coverage (ml features 94 %, model 94 %) · ruff + mypy --strict clean |
| Backend | **172 passed** · 92 % coverage (authz matrix 16 endpoints × 6 roles) |
| Frontend | **24 passed**; production build clean |
| E2E | Phase 7 **PASSED**: the operator cannot see ML; a DWT-QIM stego image made through the API scores 95 % (above the threshold) against 54 % for its cover (below), with no console errors |

Notable tests:
* JSON inference matches scikit-learn's `decision_function` to 1e-6.
* A tampered or unpinned model is refused.
* Malformed trees are rejected even when their hash matches: a self-loop (which would hang), out-of-range features,
  length mismatch, NaN values.
* QIM lattice features respond to their own algorithm only.
* Full-rate DWT QIM scores above the threshold, with the QIM group as the strongest driver.
* API: the job fails with `MODEL_INTEGRITY` when the pin does not match; audio → 415; an unknown model → 400.

## Defects found and fixed during the phase
1. The first gradient-boosted model was overconfident (predicted 8 % where 25 % were stego). Fixed with Platt scaling
   on out-of-fold scores.
2. A training-script variable (`a`) was shadowed by the per-algorithm loop and crashed the export. Renamed.
3. A feature test embedded only 42 % of capacity while asserting a full-rate signal. The test now embeds at full
   capacity.
4. A background shell loop (from an earlier phase) matched its own command line in `pgrep` and never ended. Stopped.

## Limitations
* Trained and evaluated on **synthetic** images only; real-photo performance is unmeasured. The E2E cover, from a
  slightly different generator, already scores 54 %.
* Blind to ±1 matching and weak on k-bit OPAP. The QIM features are targeted at Umbra's parameters and will not
  generalise.
* Images only (no audio model). No CNN or rich-model (SRM) features; those need a real corpus and GPU training to be
  meaningful.
* Retraining is a manual, offline step that needs a code change to the pin. That is deliberate.

## Recommended next phase
Phase 8: Reed–Solomon error correction, a robust container v2 and the robustness matrix (JPEG, noise, scaling,
cropping) that measures what each algorithm survives.
