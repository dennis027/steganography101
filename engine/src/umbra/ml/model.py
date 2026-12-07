"""Hash-pinned steganalysis models and inference.

Models are plain JSON (a gradient-boosted tree ensemble exported from
scikit-learn's HistGradientBoostingClassifier, plus metadata), never
pickles, so loading a model cannot execute code; inference is plain NumPy.
Each shipped model's SHA-256 is pinned in ``PINNED``; a file whose hash
differs is refused before it is parsed.

Output is a probability with its context (model card metrics, per-group
contributions, out-of-distribution warnings), never a yes/no answer.
"""

from __future__ import annotations

import hashlib
import itertools
import json
import math
from dataclasses import dataclass, field
from importlib import resources
from typing import Any

import numpy as np
import numpy.typing as npt

from ..core.errors import InvalidParameter, UmbraError
from ..image.io import LoadedImage
from . import features as feat

DEFAULT_MODEL = "umbra-steg-hgb-v1"
# model id → SHA-256 of the JSON file (update together with the file; see scripts/train_ml_model.py)
PINNED: dict[str, str] = {
    "umbra-steg-hgb-v1": "b4b59613283a94e71d5a9117499af6fc3a849ef925382a9b5bafbf98d3a69392",
}


class ModelIntegrityError(UmbraError):
    code = "MODEL_INTEGRITY"
    default_message = "Model integrity check failed"


class UnknownModel(UmbraError):
    code = "UNKNOWN_MODEL"
    default_message = "Unknown model"


@dataclass(frozen=True)
class Tree:
    feature: npt.NDArray[np.int64]
    threshold: npt.NDArray[np.float64]
    left: npt.NDArray[np.int64]
    right: npt.NDArray[np.int64]
    leaf: npt.NDArray[np.bool_]
    value: npt.NDArray[np.float64]
    missing_left: npt.NDArray[np.bool_]

    def path(self, x: npt.NDArray[np.float64]) -> list[int]:
        node, out = 0, [0]
        while not self.leaf[node]:
            v = x[self.feature[node]]
            go_left = bool(self.missing_left[node]) if np.isnan(v) else v <= self.threshold[node]
            node = int(self.left[node] if go_left else self.right[node])
            out.append(node)
        return out


@dataclass(frozen=True)
class TreeModel:
    model_id: str
    sha256: str
    feature_names: list[str]
    baseline: float
    trees: list[Tree]
    threshold: float
    platt: tuple[float, float] = (1.0, 0.0)
    meta: dict[str, Any] = field(default_factory=dict)

    def card(self) -> dict[str, Any]:
        return {"model_id": self.model_id, "sha256": self.sha256, "threshold": self.threshold,
                "n_features": len(self.feature_names), "n_trees": len(self.trees), **self.meta}

    def explain(self, x: npt.NDArray[np.float64]) -> tuple[float, npt.NDArray[np.float64]]:
        """Calibrated log-odds and per-feature path attributions (Saabas) in the same units.

        The attributions sum to the log-odds minus the model's bias term."""
        contrib = np.zeros(len(self.feature_names))
        raw = self.baseline
        for t in self.trees:
            path = t.path(x)
            raw += float(t.value[path[-1]])
            for parent, child in itertools.pairwise(path):
                contrib[t.feature[parent]] += t.value[child] - t.value[parent]
        a, b = self.platt
        return a * raw + b, a * contrib


_MAX_NODES = 1 << 16


def _tree(doc: dict[str, Any], n_features: int) -> Tree:
    feature = np.asarray(doc["feature"], dtype=np.int64)
    n = feature.size
    t = Tree(feature, np.asarray(doc["threshold"], dtype=np.float64),
             np.asarray(doc["left"], dtype=np.int64), np.asarray(doc["right"], dtype=np.int64),
             np.asarray(doc["leaf"], dtype=bool), np.asarray(doc["value"], dtype=np.float64),
             np.asarray(doc["missing_left"], dtype=bool))
    ok = 0 < n <= _MAX_NODES and all(
        a.shape == (n,) for a in (t.threshold, t.left, t.right, t.leaf, t.value, t.missing_left))
    internal = ~t.leaf if ok else np.zeros(0, bool)
    ok = ok and bool(np.all(np.isfinite(t.value))) and bool(
        np.all((feature[internal] >= 0) & (feature[internal] < n_features)))
    # Children must point forward: guarantees termination and in-bounds indexing.
    idx = np.arange(n)
    ok = ok and bool(np.all((t.left[internal] > idx[internal]) & (t.left[internal] < n)
                            & (t.right[internal] > idx[internal]) & (t.right[internal] < n)))
    if not ok:
        raise ValueError("malformed tree")
    return t


def load_bytes(raw: bytes, model_id: str, expected_sha256: str | None) -> TreeModel:
    digest = hashlib.sha256(raw).hexdigest()
    if not expected_sha256 or digest != expected_sha256:
        raise ModelIntegrityError("Model file does not match its pinned hash", model=model_id)
    doc = json.loads(raw)
    if doc.get("format") != "umbra.tree-ensemble" or doc.get("version") != 1:
        raise ModelIntegrityError("Unsupported model format", model=model_id)
    if doc["features"] != feat.feature_names():
        raise ModelIntegrityError("Model features do not match this engine", model=model_id)
    try:
        trees = [_tree(t, len(doc["features"])) for t in doc["trees"]]
    except (KeyError, TypeError, ValueError):
        raise ModelIntegrityError("Model parameters are malformed", model=model_id) from None
    meta = {k: v for k, v in doc.items()
            if k not in {"format", "version", "features", "trees", "baseline", "threshold",
                         "model_id", "calibration"}}
    cal = doc.get("calibration") or {}
    platt = (float(cal.get("a", 1.0)), float(cal.get("b", 0.0)))
    meta["calibration"] = cal.get("method", "none")
    return TreeModel(model_id, digest, list(doc["features"]), float(doc["baseline"]), trees,
                     float(doc["threshold"]), platt, meta)


_CACHE: dict[str, TreeModel] = {}


def load(model_id: str = DEFAULT_MODEL) -> TreeModel:
    if model_id not in PINNED:
        raise UnknownModel("Unknown model", model=model_id)
    if model_id not in _CACHE:
        raw = resources.files("umbra.ml.models").joinpath(f"{model_id}.json").read_bytes()
        _CACHE[model_id] = load_bytes(raw, model_id, PINNED[model_id])
    return _CACHE[model_id]


def list_models() -> list[dict[str, Any]]:
    return [load(m).card() for m in PINNED]


@dataclass
class Classification:
    model_id: str
    model_sha256: str
    probability: float  # model probability of stego; see the model card for calibration
    threshold: float
    label: str  # "above threshold" | "below threshold"
    contributions: dict[str, float]  # logit contribution per feature group
    top_features: list[dict[str, float | str]]
    warnings: list[str]
    limitations: list[str]

    def to_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


def _warnings(img: LoadedImage, m: TreeModel) -> list[str]:
    out = list(img.warnings)
    tr = m.meta.get("training", {})
    lo, hi = tr.get("min_side", 0), tr.get("max_side", 0)
    side = min(img.width, img.height)
    if img.format in {"JPEG", "WEBP"}:
        out.append("Lossy input: the model was trained on lossless images only; the score is "
                   "not meaningful for re-compressed files.")
    if lo and hi and not lo / 2 <= side <= hi * 4:
        out.append(f"Image size is far outside the training range ({lo}–{hi} px); "
                   "the probability may be poorly calibrated.")
    out.append("Out of distribution: the model was trained on synthetic images; real photographs "
               "may score differently.")
    return out


def classify(img: LoadedImage, model_id: str = DEFAULT_MODEL) -> Classification:
    m = load(model_id)
    if min(img.width, img.height) < 16:
        raise InvalidParameter("Image is too small for ML analysis (minimum 16×16)")
    x = feat.extract(img.pixels)
    logit, terms = m.explain(x)
    p = 1.0 / (1.0 + math.exp(-max(-50.0, min(50.0, logit))))
    groups = {name: round(float(terms[s].sum()), 4) for name, s in feat.feature_groups().items()}
    order = np.argsort(-np.abs(terms))[:5]
    top: list[dict[str, float | str]] = [
        {"feature": m.feature_names[i], "contribution": round(float(terms[i]), 4)} for i in order]
    return Classification(m.model_id, m.sha256, round(p, 4), m.threshold,
                          "above threshold" if p >= m.threshold else "below threshold",
                          groups, top, _warnings(img, m), list(m.meta.get("limitations", [])))
