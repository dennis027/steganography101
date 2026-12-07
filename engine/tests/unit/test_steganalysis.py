"""Phase 6: statistical steganalysis (FR-ANA-*). Thresholds come from the calibration runs
documented in docs/algorithms/steganalysis.md."""

import numpy as np
import pytest
from scipy.ndimage import gaussian_filter

from umbra import pipeline
from umbra.analysis import detectors as d
from umbra.analysis.report import analyze, lsb_plane, verdict_from
from umbra.audio.io import LoadedAudio
from umbra.core.registry import get_algorithm
from umbra.image.io import LoadedImage

KEY = b"k" * 32


def photo_like(seed: int, n: int = 256) -> np.ndarray:
    r = np.random.default_rng(seed)
    b = gaussian_filter(r.normal(0, 1, (n, n, 3)), (2, 2, 0))
    b = (b - b.min()) / np.ptp(b)
    g = np.linspace(0, 1, n)[None, :, None]
    return np.clip((0.7 * b + 0.3 * g) * 255 + r.normal(0, 2, b.shape), 0, 255).astype(np.uint8)


def embed(px, algo_id, rate, seed=0):
    algo = get_algorithm(algo_id)
    bits = np.random.default_rng(seed).integers(0, 2, int(algo.capacity_bits(px) * rate),
                                                dtype=np.uint8)
    return algo.embed_bits(px, bits, KEY)


def rows(px):
    return px.transpose(2, 0, 1).reshape(-1, px.shape[1])


@pytest.mark.statistical
@pytest.mark.parametrize("seed", range(4))
def test_clean_covers_estimate_near_zero(seed):
    s = rows(photo_like(seed))
    assert abs(d.rs_analysis(s).raw) < 0.08
    assert abs(d.sample_pair_analysis(s).raw) < 0.08
    assert analyze(LoadedImage(photo_like(seed), None, "PNG", "RGB")).verdict in {"NO_EVIDENCE", "WEAK"}


@pytest.mark.statistical
@pytest.mark.parametrize("algo_id", ["image.lsb.sequential.v1", "image.lsb.random.v1"])
@pytest.mark.parametrize("rate", [0.2, 0.5, 1.0])
def test_rs_and_spa_track_lsb_replacement_rate(algo_id, rate):
    s = rows(embed(photo_like(1), algo_id, rate))
    assert d.rs_analysis(s).rate == pytest.approx(rate, abs=0.1)
    assert d.sample_pair_analysis(s).rate == pytest.approx(rate, abs=0.1)


@pytest.mark.statistical
@pytest.mark.parametrize("rate,expected", [(0.3, "STRONG"), (1.0, "STRONG")])
def test_verdicts_for_lsb_replacement(rate, expected):
    rep = analyze(LoadedImage(embed(photo_like(2), "image.lsb.random.v1", rate), None, "PNG", "RGB"))
    assert rep.verdict == expected
    assert rep.estimated_rate == pytest.approx(rate, abs=0.12)
    assert rep.reasons and rep.limitations


@pytest.mark.statistical
@pytest.mark.parametrize("algo_id", ["image.lsb.matching.v1", "image.dct.qim.v1"])
def test_known_blind_spots_are_not_detected(algo_id):
    """Documented limitation: ±1 matching and QIM do not trigger LSB-replacement detectors."""
    rep = analyze(LoadedImage(embed(photo_like(3), algo_id, 1.0), None, "PNG", "RGB"))
    assert rep.verdict in {"NO_EVIDENCE", "WEAK"}
    assert any("matching" in x for x in rep.limitations)


def test_chi_square_sequential_and_whole():
    px = photo_like(4)
    full = d.chi_square_attack(rows(embed(px, "image.lsb.sequential.v1", 1.0)))
    assert full.p_value > 0.99 and full.sequential_fraction == 1.0 and full.applicable
    assert len(full.curve) == 50 and all(0 <= p <= 1 for _, p in full.curve)
    half = d.chi_square_attack(rows(embed(px, "image.lsb.sequential.v1", 0.5)), steps=20)
    late = [p for f, p in half.curve if f >= 0.95]
    assert min(p for f, p in half.curve if f <= 0.4) > 0.9 and late[-1] < min(
        p for f, p in half.curve if f <= 0.4)


def test_marked_header_is_a_signature():
    img = LoadedImage(photo_like(5), None, "PNG", "RGB")
    res = pipeline.embed(img, pipeline.Payload.from_text("hi"), "image.dct.qim.v1")
    rep = analyze(res.stego)
    assert rep.verdict == "STRONG" and rep.signature["algorithm"] == "image.dct.qim.v1"
    assert "Umbra container header" in rep.reasons[0]


def test_verdict_rules():
    assert verdict_from(0.0, 0.0, 0.1, None)[0] == "NO_EVIDENCE"
    assert verdict_from(0.12, 0.02, 0.1, None)[0] == "WEAK"
    assert verdict_from(0.07, 0.07, 0.1, None)[0] == "WEAK"
    assert verdict_from(0.15, 0.12, 0.1, None)[0] == "MODERATE"
    assert verdict_from(0.15, 0.12, 0.999, None)[0] == "STRONG"
    assert verdict_from(0.3, 0.3, 0.1, None)[0] == "STRONG"
    assert verdict_from(None, None, 0.0, None, rates_applicable=False, chi_applicable=False)[0] \
        == "INCONCLUSIVE"
    assert verdict_from(0.9, 0.9, 1.0, None, rates_applicable=False, chi_applicable=False)[0] \
        == "INCONCLUSIVE"
    assert verdict_from(0.0, 0.0, 0.0, {"algorithm": "x"})[0] == "STRONG"


def tone(amp, noise, rate=0.0, seed=0):
    rng = np.random.default_rng(seed)
    t = np.arange(44100 * 3) / 44100
    x = amp * np.sin(2 * np.pi * 220 * t) + noise * rng.normal(size=t.size)
    s = np.clip(np.rint(x * 32767), -32768, 32767).astype(np.int16)[:, None]
    if rate:
        s = embed(s, "audio.wav.lsb.v1", rate, seed)
    return LoadedAudio(s, 44100, 16)


@pytest.mark.statistical
def test_audio_loud_noisy_is_inconclusive_not_clean_or_positive():
    for rate in (0.0, 1.0):
        rep = analyze(tone(0.3, 0.02, rate))
        assert rep.verdict == "INCONCLUSIVE" and rep.estimated_rate is None
        assert not rep.overall.rates_applicable and not rep.overall.chi_square.applicable


@pytest.mark.statistical
@pytest.mark.parametrize("rate", [0.3, 1.0])
def test_audio_quiet_passages_are_analysable(rate):
    rep = analyze(tone(0.003, 0.0002, rate))
    assert rep.overall.rates_applicable
    assert rep.verdict == "STRONG" and rep.estimated_rate == pytest.approx(rate, abs=0.25)


def test_report_shape_and_artefacts():
    img = LoadedImage(photo_like(6, 64), None, "PNG", "RGB")
    rep = analyze(img).to_dict()
    assert [c["channel"] for c in rep["channels"]] == ["R", "G", "B"]
    assert len(rep["overall"]["histogram"]) == 256
    assert set(rep["overall"]) >= {"chi_square", "rs", "spa", "pair_imbalance", "lsb_ones"}
    plane = lsb_plane(img)
    assert plane.shape == (64, 64) and set(np.unique(plane)) <= {0, 255}
    jpeg = LoadedImage(img.pixels, None, "JPEG", "RGB")
    assert any("Lossy" in w for w in analyze(jpeg).warnings)


def test_tiny_and_degenerate_inputs_do_not_crash():
    for px in (np.zeros((2, 2, 3), np.uint8), np.full((64, 64, 1), 200, np.uint8)):
        rep = analyze(LoadedImage(px, None, "PNG", "RGB" if px.shape[2] == 3 else "L"))
        assert rep.verdict in {"NO_EVIDENCE", "INCONCLUSIVE", "WEAK"}
    silent = analyze(LoadedAudio(np.zeros((5000, 1), np.int16), 8000, 16))
    assert any("silence" in w for w in silent.warnings)


def test_histogram_start_labels_bins():
    from umbra.analysis.report import analyze
    from umbra.audio.io import LoadedAudio
    from umbra.image.io import LoadedImage

    px = np.full((8, 8, 1), 100, dtype=np.uint8)
    px[0, 0, 0] = 90
    rep = analyze(LoadedImage(px, None, "PNG", "L")).to_dict()
    o = rep["overall"]
    assert o["histogram_start"] == 90 and o["histogram"][10] == 63 and o["histogram"][0] == 1
    s = np.full((4000, 1), 1000, dtype=np.int16)
    s[0, 0] = -30000  # far outside the window: not folded into an edge bin
    a = analyze(LoadedAudio(s, 8000, 16)).to_dict()["overall"]
    assert sum(a["histogram"]) == 3999
    assert a["histogram"][1000 - a["histogram_start"]] == 3999
