"""Side-by-side comparison of embedding algorithms on one cover and payload (FR-IMG-09).

Every run embeds the same payload, measures distortion, extracts it again and
checks the SHA-256, so a reported result is always a *verified* round trip.
Nothing is estimated: if an algorithm cannot hold the payload or fails, the run
says so with the engine's error code.

Each verified stego output is also run through the statistical steganalysis
detectors (chi-square, RS, SPA), so ``detectability`` reports what a defender
would measure on it, including when the detectors are blind to the method.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from . import pipeline
from .core import container as c
from .core.errors import UmbraError
from .core.registry import get_algorithm, list_algorithms
from .core.types import CapacityReport


@dataclass
class AlgorithmRun:
    algorithm: str
    name: str
    domain: str
    keyed: bool
    status: str  # ok | does_not_fit | requires_password | failed
    capacity: CapacityReport
    quality: Any = None  # ImageQuality | AudioQuality
    embed_ms: float | None = None
    extract_ms: float | None = None
    roundtrip_verified: bool | None = None
    error_code: str | None = None
    detectability: dict[str, Any] | None = None
    stego: Any = field(default=None, repr=False)

    def to_dict(self) -> dict[str, Any]:
        return {
            "algorithm": self.algorithm,
            "name": self.name,
            "domain": self.domain,
            "keyed": self.keyed,
            "status": self.status,
            "capacity": self.capacity.to_dict(),
            "quality": self.quality.to_dict() if self.quality else None,
            "embed_ms": self.embed_ms,
            "extract_ms": self.extract_ms,
            "roundtrip_verified": self.roundtrip_verified,
            "error_code": self.error_code,
            "detectability": self.detectability,
        }


def compare_algorithms(
    cover: pipeline.CarrierMedia,
    payload: pipeline.Payload,
    algorithm_ids: list[str] | None = None,
    *,
    password: str | None = None,
    kdf_params: c.KdfParams | None = None,
    with_ssim: bool = True,
    keep_stego: bool = False,
) -> list[AlgorithmRun]:
    """Embed ``payload`` with each algorithm and report verified quality and timing."""
    algos = ([get_algorithm(a, cover.media) for a in algorithm_ids] if algorithm_ids
             else list_algorithms(cover.media))
    runs: list[AlgorithmRun] = []
    for algo in algos:
        encrypted = bool(password)
        cap = pipeline.capacity_report(cover, algo.id, payload, encrypted=encrypted or algo.keyed)
        run = AlgorithmRun(algo.id, algo.name, algo.domain, algo.keyed, "ok", cap)
        if algo.keyed and not password:
            run.status = "requires_password"
        elif cap.fits is False:
            run.status = "does_not_fit"
            run.error_code = "CAPACITY_EXCEEDED"
        else:
            _execute(run, cover, payload, password, kdf_params, with_ssim, keep_stego)
        runs.append(run)
    return runs


def _execute(run: AlgorithmRun, cover: pipeline.CarrierMedia, payload: pipeline.Payload,
             password: str | None, kdf_params: c.KdfParams | None, with_ssim: bool,
             keep_stego: bool) -> None:
    try:
        t0 = time.perf_counter()
        res = pipeline.embed(cover, payload, run.algorithm, password=password,
                             kdf_params=kdf_params, with_ssim=with_ssim)
        t1 = time.perf_counter()
        out = pipeline.extract(res.stego, run.algorithm, password=password)
        t2 = time.perf_counter()
    except UmbraError as exc:
        run.status = "does_not_fit" if exc.code == "CAPACITY_EXCEEDED" else "failed"
        run.error_code = exc.code
        return
    run.quality = res.quality
    run.capacity = res.capacity
    run.embed_ms = round((t1 - t0) * 1000, 2)
    run.extract_ms = round((t2 - t1) * 1000, 2)
    run.roundtrip_verified = out.data == payload.data and out.integrity_verified
    if not run.roundtrip_verified:
        run.status = "failed"
        run.error_code = "ROUNDTRIP_MISMATCH"
    if run.status == "ok":
        run.detectability = _detectability(res.stego)
    if keep_stego:
        run.stego = res.stego


def _detectability(stego: Any) -> dict[str, Any]:
    from .analysis.report import analyze, verdict_from

    rep = analyze(stego)
    o = rep.overall
    # The statistical verdict ignores the marked header, so algorithms can be compared on
    # what a detector sees in the signal itself (the stealth profile has no header).
    statistical, _ = verdict_from(o.rs.rate, o.spa.rate, o.chi_square.p_value, None,
                                  rates_applicable=o.rates_applicable,
                                  chi_applicable=o.chi_square.applicable)
    return {"verdict": rep.verdict, "statistical_verdict": statistical,
            "estimated_rate": rep.estimated_rate,
            "rs_rate": o.rs.rate if o.rates_applicable else None,
            "spa_rate": o.spa.rate if o.rates_applicable else None,
            "chi_square_p": o.chi_square.p_value if o.chi_square.applicable else None,
            "signature": rep.signature is not None}
