import pytest

from tests.conftest import encode, natural_like
from umbra import pipeline
from umbra.benchmark import compare_algorithms
from umbra.core import container as c
from umbra.image.algorithms import list_algorithms
from umbra.image.io import load_image

FAST = c.KdfParams(m_kib=8192, t=1, p=1)


def cover(n=96):
    return load_image(encode(natural_like(n, n, 3, seed=5)))


def test_compare_without_password_skips_keyed():
    runs = compare_algorithms(cover(), pipeline.Payload.from_text("compare me" * 5), with_ssim=False)
    by = {r.algorithm: r for r in runs}
    assert len(runs) == len(list_algorithms("image"))
    for r in runs:
        if r.keyed:
            assert r.status == "requires_password" and r.quality is None
        elif r.algorithm == "image.dct.luma.qim.v1":
            # 3 bits per 64 pixels: a 96×96 cover is honestly reported as too small.
            assert r.status == "does_not_fit" and r.capacity.fits is False
            assert r.error_code == "CAPACITY_EXCEEDED" and r.quality is None
        else:
            assert r.status == "ok", (r.algorithm, r.error_code)
            assert r.roundtrip_verified is True
            assert r.embed_ms is not None and r.extract_ms is not None
            assert r.detectability is not None and r.detectability["signature"] is True
            assert r.detectability["statistical_verdict"] in (
                "NO_EVIDENCE", "WEAK", "MODERATE", "STRONG", "INCONCLUSIVE")
    # Distortion ordering that theory predicts at the same payload.
    assert by["image.lsb.sequential.v1"].quality.mse < by["image.lsb.k3.v1"].quality.mse * 4


def test_compare_with_password_runs_keyed_and_reports_fit():
    big = pipeline.Payload.from_file(bytes(range(256)) * 12, "blob.bin")
    runs = compare_algorithms(cover(), big, ["image.lsb.random.v1", "image.dct.qim.v1"],
                              password="pw", kdf_params=FAST, with_ssim=False, keep_stego=True)
    rnd, dct = runs
    assert rnd.status == "ok" and rnd.roundtrip_verified and rnd.stego is not None
    assert dct.status == "does_not_fit" and dct.error_code == "CAPACITY_EXCEEDED"
    d = rnd.to_dict()
    assert "stego" not in d and d["capacity"]["fits"] is True


def test_unknown_algorithm_rejected():
    from umbra.core.errors import InvalidParameter

    with pytest.raises(InvalidParameter):
        compare_algorithms(cover(), pipeline.Payload.from_text("x"), ["nope"])
