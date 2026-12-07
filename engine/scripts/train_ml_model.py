# ruff: noqa: N806, E501  (X is the conventional design-matrix name; long metadata strings)
"""Train, evaluate and export the ML steganalysis model (Phase 7).

The dataset is synthetic and controlled: each cover is generated from a seeded
random family, and one stego image is made from the same cover with a
uniformly chosen Umbra image algorithm at a rate of 10–100 % of its capacity.
Covers are split 70/30 *by cover*, so a cover and its stego twin are never on
both sides. The exported model is the one trained on the 70 % split: the
reported held-out metrics describe exactly the shipped model.

The model is scikit-learn's HistGradientBoostingClassifier, exported tree by
tree to JSON (no pickle). The decision threshold is chosen on out-of-fold
predictions *within the training split* for a 5 % false-positive rate; the
30 % test split is used only once, for the reported metrics.

    python scripts/train_ml_model.py [--covers 2000] [--out src/umbra/ml/models]

Requires scikit-learn (training only; inference is NumPy). After retraining,
update ``PINNED`` in ``umbra/ml/model.py`` with the printed SHA-256.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np
from scipy.ndimage import gaussian_filter

from umbra.core.registry import get_algorithm, list_algorithms
from umbra.ml import features as feat

KEY = b"umbra-ml-training-key-0000000000"
MODEL_ID = "umbra-steg-hgb-v1"
TARGET_FPR = 0.05
HGB_PARAMS = {"max_iter": 200, "learning_rate": 0.1, "max_leaf_nodes": 31, "random_state": 0}
SIDES = (96, 128, 160, 192, 224)


def make_cover(seed: int) -> np.ndarray:
    r = np.random.default_rng(seed)
    n = int(r.choice(SIDES))
    m = int(r.choice(SIDES))
    c = 3 if r.random() < 0.8 else 1
    kind = r.integers(0, 3)
    if kind == 0:  # smooth "photo-like": blurred noise + gradient
        b = gaussian_filter(r.normal(0, 1, (n, m, c)), (r.uniform(1, 4), r.uniform(1, 4), 0))
        b = (b - b.min()) / max(1e-9, np.ptp(b))
        g = np.linspace(0, 1, m)[None, :, None] * r.uniform(0, 0.6)
        x = (0.6 * b + g) * r.uniform(150, 255)
    elif kind == 1:  # textured: sums of oriented sinusoids
        yy, xx = np.mgrid[0:n, 0:m]
        x = np.zeros((n, m, c))
        for _ in range(r.integers(2, 6)):
            f, th, ph = r.uniform(0.01, 0.2), r.uniform(0, np.pi), r.uniform(0, 2 * np.pi)
            wave = np.sin(2 * np.pi * f * (xx * np.cos(th) + yy * np.sin(th)) + ph)
            x += r.uniform(10, 50) * wave[..., None]
        x += 128
    else:  # piecewise-flat regions with soft edges (cartoon-like)
        x = np.zeros((n, m, c)) + r.uniform(30, 220, c)
        for _ in range(r.integers(3, 10)):
            y0, x0 = r.integers(0, n), r.integers(0, m)
            x[y0:y0 + r.integers(10, n), x0:x0 + r.integers(10, m)] = r.uniform(0, 255, c)
        x = gaussian_filter(x, (r.uniform(0.5, 2), r.uniform(0.5, 2), 0))
    x = x + r.normal(0, r.uniform(0.3, 4), x.shape)  # sensor noise
    return np.clip(np.rint(x), 0, 255).astype(np.uint8)


def sample(seed: int) -> list[tuple[np.ndarray, int, str, float, int]]:
    r = np.random.default_rng(10_000 + seed)
    cover = make_cover(seed)
    algos = [a.id for a in list_algorithms("image")]
    algo_id = algos[int(r.integers(0, len(algos)))]
    algo = get_algorithm(algo_id)
    rate = float(r.uniform(0.1, 1.0))
    n = int(algo.capacity_bits(cover) * rate)
    bits = r.integers(0, 2, n, dtype=np.uint8)
    try:
        stego = algo.embed_bits(cover, bits, KEY)
    except Exception:  # e.g. QIM on a saturated synthetic cover
        return [(feat.extract(cover), 0, "cover", 0.0, seed)]
    return [(feat.extract(cover), 0, "cover", 0.0, seed),
            (feat.extract(stego), 1, algo_id, rate, seed)]


def export_trees(clf: Any) -> tuple[float, list[dict[str, list[Any]]]]:
    trees = []
    for (pred,) in clf._predictors:  # one predictor per iteration (binary task)
        n = pred.nodes
        trees.append({
            "feature": [int(v) for v in n["feature_idx"]],
            "threshold": [float(v) for v in n["num_threshold"]],
            "left": [int(v) for v in n["left"]],
            "right": [int(v) for v in n["right"]],
            "leaf": [bool(v) for v in n["is_leaf"]],
            "value": [round(float(v), 10) for v in n["value"]],
            "missing_left": [bool(v) for v in n["missing_go_to_left"]],
        })
    return float(np.ravel(clf._baseline_prediction)[0]), trees


def main() -> None:
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.metrics import brier_score_loss, roc_auc_score
    from sklearn.model_selection import GroupKFold, cross_val_predict

    ap = argparse.ArgumentParser()
    ap.add_argument("--covers", type=int, default=2000)
    ap.add_argument("--out", default=str(Path(__file__).parents[1] / "src/umbra/ml/models"))
    args = ap.parse_args()
    t0 = time.time()
    with ProcessPoolExecutor() as ex:
        rows = [x for chunk in ex.map(sample, range(args.covers), chunksize=16) for x in chunk]
    X = np.array([r[0] for r in rows])
    y = np.array([r[1] for r in rows])
    algo = np.array([r[2] for r in rows])
    rate = np.array([r[3] for r in rows])
    cover_id = np.array([r[4] for r in rows])
    train = (cover_id % 10) < 7
    test = ~train

    from sklearn.linear_model import LogisticRegression

    oof_raw = cross_val_predict(HistGradientBoostingClassifier(**HGB_PARAMS), X[train],
                                y[train], groups=cover_id[train], cv=GroupKFold(5),
                                method="decision_function")
    # Platt scaling on out-of-fold scores: boosted trees are over-confident on their own.
    platt = LogisticRegression(C=1e6).fit(oof_raw[:, None], y[train])
    pa, pb = float(platt.coef_[0, 0]), float(platt.intercept_[0])

    def calibrated(raw: np.ndarray) -> np.ndarray:
        return 1.0 / (1.0 + np.exp(-(pa * raw + pb)))  # type: ignore[no-any-return]

    oof = calibrated(oof_raw)
    thr = float(np.quantile(oof[y[train] == 0], 1 - TARGET_FPR))
    clf = HistGradientBoostingClassifier(**HGB_PARAMS).fit(X[train], y[train])
    p = calibrated(clf.decision_function(X[test]))
    yt = y[test]
    metrics: dict[str, Any] = {
        "held_out_samples": int(test.sum()),
        "auc": round(float(roc_auc_score(yt, p)), 4),
        "threshold_selection": f"out-of-fold training predictions, target FPR {TARGET_FPR:.0%}",
        "accuracy": round(float(np.mean((p >= thr) == yt)), 4),
        "false_positive_rate": round(float(np.mean(p[yt == 0] >= thr)), 4),
        "true_positive_rate": round(float(np.mean(p[yt == 1] >= thr)), 4),
        "brier_score": round(float(brier_score_loss(yt, p)), 4),
    }
    per: dict[str, dict[str, Any]] = {}
    at, rt = algo[test], rate[test]
    for a in sorted(set(at) - {"cover"}):
        sel = at == a
        bins: dict[str, Any] = defaultdict(dict)
        for lo, hi in ((0.1, 0.4), (0.4, 0.7), (0.7, 1.01)):
            s = sel & (rt >= lo) & (rt < hi)
            if s.sum():
                bins[f"{int(lo * 100)}-{min(100, int(hi * 100))}%"] = {
                    "n": int(s.sum()), "detection_rate": round(float(np.mean(p[s] >= thr)), 3)}
        per[a] = {"n": int(sel.sum()), "detection_rate": round(float(np.mean(p[sel] >= thr)), 3),
                  "mean_probability": round(float(p[sel].mean()), 3), "by_rate": dict(bins)}
    calib = []
    for lo in np.arange(0, 1, 0.2):
        s = (p >= lo) & (p < lo + 0.2 + (1e-9 if lo >= 0.8 else 0))
        if s.sum():
            calib.append({"bin": f"{lo:.1f}-{lo + 0.2:.1f}", "n": int(s.sum()),
                          "mean_predicted": round(float(p[s].mean()), 3),
                          "observed_stego": round(float(yt[s].mean()), 3)})
    metrics["per_algorithm"] = per
    metrics["calibration"] = calib

    baseline, trees = export_trees(clf)
    doc = {
        "format": "umbra.tree-ensemble", "version": 1, "model_id": MODEL_ID,
        "kind": "gradient-boosted decision trees on hand-designed features",
        "feature_set": "umbra.ml.features v1 (SPAM-1 T=3, LSB statistics, histogram shape, "
                       "QIM lattice)",
        "features": feat.feature_names(),
        "baseline": baseline,
        "trees": trees,
        "calibration": {"method": "platt (out-of-fold, training split)", "a": round(pa, 8),
                        "b": round(pb, 8)},
        "threshold": round(thr, 6),
        "training": {
            "dataset": "synthetic controlled (photo-like, textured, cartoon-like covers with sensor noise)",
            "covers": args.covers, "samples": len(y), "train_samples": int(train.sum()),
            "split": "70/30 by cover (cover id mod 10)", "rates": "10-100 % of algorithm capacity",
            "algorithms": sorted(set(algo) - {"cover"}), "min_side": min(SIDES),
            "max_side": max(SIDES),
            "sklearn_estimator": f"HistGradientBoostingClassifier({HGB_PARAMS})",
            "seconds": round(time.time() - t0, 1),
        },
        "metrics": metrics,
        "intended_use": "Triage aid ranking lossless images for closer inspection; an Umbra "
                        "research/teaching platform model.",
        "limitations": [
            "Trained and evaluated on synthetic images only; real-photo performance is unmeasured.",
            "Only Umbra's own image algorithms were seen in training; other tools are out of scope.",
            "LSB matching (±1) and 2/3-bit OPAP embedding are largely undetected (see per-algorithm metrics).",
            "QIM features are tuned to Umbra's DCT Δ=16 and Haar Δ=6 parameters.",
            "Payloads below ~10 % of capacity were not in the training data and are usually missed.",
            "Lossy (JPEG/WEBP) or resized images are out of distribution.",
            "A probability is not proof; combine with statistical analysis and case context.",
        ],
    }
    raw = (json.dumps(doc, sort_keys=True, separators=(",", ":")) + "\n").encode()
    out = Path(args.out) / f"{MODEL_ID}.json"
    out.write_bytes(raw)
    print(json.dumps({k: v for k, v in metrics.items() if k != "per_algorithm"}, indent=1))
    for a, v in per.items():
        print(f"{a:28s} n={v['n']:4d} det={v['detection_rate']:.3f} by_rate={dict(v['by_rate'])}")
    print("written", out, "sha256", hashlib.sha256(raw).hexdigest())


if __name__ == "__main__":
    main()
