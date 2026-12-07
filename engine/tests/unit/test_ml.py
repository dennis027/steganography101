"""Phase 7: ML steganalysis — features, hash-pinned JSON models, inference."""

import hashlib
import json
import math
from importlib import resources

import numpy as np
import pytest

from umbra.core.registry import get_algorithm
from umbra.image.io import LoadedImage
from umbra.ml import features as feat
from umbra.ml import model as ml

KEY = b"k" * 32


def cover(seed=0, n=160):
    from scipy.ndimage import gaussian_filter

    r = np.random.default_rng(seed)
    b = gaussian_filter(r.normal(0, 1, (n, n, 3)), (2, 2, 0))
    b = (b - b.min()) / np.ptp(b)
    return np.clip(b * 200 + 20 + r.normal(0, 2, b.shape), 0, 255).astype(np.uint8)


def img(px):
    return LoadedImage(px, None, "PNG", "RGB")


def raw_model():
    return resources.files("umbra.ml.models").joinpath(f"{ml.DEFAULT_MODEL}.json").read_bytes()


def test_feature_vector_shape_and_groups():
    x = feat.extract(cover())
    assert x.shape == (len(feat.feature_names()),) == (113,)
    assert np.all(np.isfinite(x))
    covered = sorted(i for s in feat.feature_groups().values() for i in range(s.start, s.stop))
    assert covered == list(range(113))


def test_qim_lattice_features_respond_only_to_their_algorithm():
    px = cover()
    base = feat.extract(px)
    algo = get_algorithm("image.dct.qim.v1")
    bits = np.random.default_rng(1).integers(0, 2, algo.capacity_bits(px), dtype=np.uint8)
    dct = feat.extract(algo.embed_bits(px, bits, KEY))
    names = feat.feature_names()
    i = names.index("qim_dct_used")
    assert dct[i] > 0.8 > base[i]
    assert abs(dct[names.index("qim_dct_control")] - base[names.index("qim_dct_control")]) < 0.1


def test_shipped_model_is_pinned_and_loads():
    raw = raw_model()
    assert hashlib.sha256(raw).hexdigest() == ml.PINNED[ml.DEFAULT_MODEL]
    m = ml.load()
    card = m.card()
    assert card["metrics"]["auc"] > 0.7 and card["n_trees"] > 10
    assert card["limitations"] and card["training"]["algorithms"]


def test_tampered_or_unpinned_model_is_refused():
    raw = raw_model()
    doc = json.loads(raw)
    doc["baseline"] += 1.0
    tampered = json.dumps(doc).encode()
    with pytest.raises(ml.ModelIntegrityError):
        ml.load_bytes(tampered, "x", ml.PINNED[ml.DEFAULT_MODEL])
    with pytest.raises(ml.ModelIntegrityError):
        ml.load_bytes(raw, "x", None)
    with pytest.raises(ml.UnknownModel):
        ml.load("no-such-model")


@pytest.mark.parametrize("mutate", [
    lambda t: t.update(left=[0] * len(t["left"])),  # self-loop: must not hang
    lambda t: t.update(feature=[10_000] * len(t["feature"])),
    lambda t: t.update(value=t["value"][:-1]),
    lambda t: t.update(value=[float("nan")] * len(t["value"])),
])
def test_malformed_trees_rejected_even_when_hash_matches(mutate):
    doc = json.loads(raw_model())
    mutate(doc["trees"][0])
    raw = json.dumps(doc).encode()
    with pytest.raises(ml.ModelIntegrityError):
        ml.load_bytes(raw, "x", hashlib.sha256(raw).hexdigest())


def test_classification_is_a_probability_with_consistent_attributions():
    m = ml.load()
    res = ml.classify(img(cover(3)))
    assert 0.0 <= res.probability <= 1.0
    assert res.label in ("above threshold", "below threshold")
    x = feat.extract(cover(3))
    logit, contrib = m.explain(x)
    assert math.isclose(1 / (1 + math.exp(-logit)), res.probability, abs_tol=1e-4)
    roots = sum(float(t.value[0]) for t in m.trees)
    a, b = m.platt
    assert math.isclose(contrib.sum(), logit - (a * (m.baseline + roots) + b), abs_tol=1e-6)
    assert set(res.contributions) == set(feat.feature_groups())
    assert any("synthetic" in w for w in res.warnings)


def test_full_rate_dwt_qim_scores_high():
    px = cover(5)
    algo = get_algorithm("image.dwt.haar.qim.v1")
    bits = np.random.default_rng(0).integers(0, 2, algo.capacity_bits(px), dtype=np.uint8)
    res = ml.classify(img(algo.embed_bits(px, bits, KEY)))
    assert res.probability >= res.threshold
    assert max(res.contributions, key=lambda k: res.contributions[k]) == "QIM lattice"


def test_inference_matches_scikit_learn():
    sk = pytest.importorskip("sklearn.ensemble")
    import importlib.util
    import sys
    from pathlib import Path

    path = Path(__file__).parents[2] / "scripts" / "train_ml_model.py"
    spec = importlib.util.spec_from_file_location("train_ml_model", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["train_ml_model"] = mod
    spec.loader.exec_module(mod)
    r = np.random.default_rng(0)
    X = r.normal(size=(400, 113))
    y = (X[:, 0] + X[:, 5] ** 2 > 1).astype(int)
    clf = sk.HistGradientBoostingClassifier(max_iter=20, random_state=0).fit(X, y)
    baseline, trees = mod.export_trees(clf)
    doc = {"format": "umbra.tree-ensemble", "version": 1, "features": feat.feature_names(),
           "baseline": baseline, "trees": trees, "threshold": 0.5}
    raw = json.dumps(doc).encode()
    m = ml.load_bytes(raw, "t", hashlib.sha256(raw).hexdigest())
    ours = [m.explain(x)[0] for x in X[:50]]
    np.testing.assert_allclose(ours, clf.decision_function(X[:50]), atol=1e-6)


def test_tiny_image_rejected():
    from umbra.core.errors import InvalidParameter

    with pytest.raises(InvalidParameter):
        ml.classify(img(np.zeros((8, 8, 3), np.uint8)))
