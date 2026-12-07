# Model Card: `umbra-steg-hgb-v1`

| | |
|---|---|
| Model | gradient-boosted decision trees on hand-designed features, 200 trees, 113 features |
| Features | umbra.ml.features v1 (SPAM-1 T=3, LSB statistics, histogram shape, QIM lattice) (`umbra.ml.features`) |
| Probability | Platt-calibrated on out-of-fold training scores (a = 0.47774772, b = -0.02819749) |
| Operating threshold | 0.657, chosen on out-of-fold training predictions for a 5 % false-positive rate |
| File | `engine/src/umbra/ml/models/umbra-steg-hgb-v1.json` (plain JSON, no pickle) |
| SHA-256 (pinned) | `b4b59613283a94e71d5a9117499af6fc3a849ef925382a9b5bafbf98d3a69392` |
| Reproduce | `python engine/scripts/train_ml_model.py --covers 2000` (then re-pin the printed hash) |

## Intended use
Triage aid ranking lossless images for closer inspection; an Umbra research/teaching platform model. The output is a probability, shown with the error rates below. It is not a verdict.

## Training data
* synthetic controlled (photo-like, textured, cartoon-like covers with sensor noise): 2000 seeded covers, sides 96–224 px, 80 % RGB and 20 % greyscale,
  with sensor noise σ 0.3–4.
* Each cover yields one clean sample and one stego sample, made with a uniformly chosen algorithm out of
  8, at 10-100 % of algorithm capacity. Total 4000 samples; 2800 used for training.
* Split 70/30 by cover (cover id mod 10): a cover and its stego twin are always on the same side.

## Held-out results (1200 samples, used once)
| AUC | Accuracy | False-positive rate | Detection rate | Brier score |
|---|---|---|---|---|
| 0.819 | 76.3 % | 3.2 % | 55.8 % | 0.162 |

### Detection by algorithm and embedding rate (share of capacity)
| Algorithm | n | Overall | 10-40% | 40-70% | 70-100% | Mean probability |
|---|---|---|---|---|---|---|
| `image.dct.qim.v1` | 91 | 80 % | 42 % | 92 % | 97 % | 0.80 |
| `image.dwt.haar.qim.v1` | 71 | 96 % | 89 % | 100 % | 100 % | 0.91 |
| `image.lsb.adaptive.v1` | 84 | 71 % | 45 % | 79 % | 93 % | 0.76 |
| `image.lsb.k2.v1` | 67 | 13 % | 0 % | 9 % | 26 % | 0.43 |
| `image.lsb.k3.v1` | 80 | 20 % | 19 % | 24 % | 18 % | 0.47 |
| `image.lsb.matching.v1` | 81 | 2 % | 0 % | 7 % | 0 % | 0.30 |
| `image.lsb.random.v1` | 63 | 82 % | 58 % | 100 % | 100 % | 0.84 |
| `image.lsb.sequential.v1` | 63 | 87 % | 67 % | 95 % | 100 % | 0.87 |

### Calibration
| Predicted | n | Mean predicted | Observed share with data |
|---|---|---|---|
| 0.0-0.2 | 183 | 13 % | 17 % |
| 0.2-0.4 | 440 | 30 % | 33 % |
| 0.4-0.6 | 195 | 48 % | 38 % |
| 0.6-0.8 | 81 | 70 % | 74 % |
| 0.8-1.0 | 301 | 93 % | 96 % |

## How to read the results
* Detection is strong for QIM, because the targeted lattice features find it. It is good for LSB replacement above
  about 40 % of capacity, which is consistent with the statistical detectors.
* Detection is **near chance for ±1 matching and 2/3-bit OPAP**. These add noise that is small compared with the
  variation between covers, and first-order SPAM features cannot separate them on this data. A low probability is
  therefore not evidence that an image is clean.
* Explanations use tree path attribution (Saabas), summed per feature group and in the same log-odds units as the
  calibrated score. They are approximate and show which evidence the model used, not causes.

## Limitations
* Trained and evaluated on synthetic images only; real-photo performance is unmeasured.
* Only Umbra's own image algorithms were seen in training; other tools are out of scope.
* LSB matching (±1) and 2/3-bit OPAP embedding are largely undetected (see per-algorithm metrics).
* QIM features are tuned to Umbra's DCT Δ=16 and Haar Δ=6 parameters.
* Payloads below ~10 % of capacity were not in the training data and are usually missed.
* Lossy (JPEG/WEBP) or resized images are out of distribution.
* A probability is not proof; combine with statistical analysis and case context.

## Security
* The model is loaded only after its SHA-256 matches the pinned value. Its structure is then validated: forward-only
  child links (which guarantees termination), in-range feature indices and finite values.
* The JSON format cannot carry code. Retraining requires a code change to the pin, which goes through review.
