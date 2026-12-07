"""Robustness matrix (FR-ROB-*): which algorithm and ECC level survive which processing.

For each (algorithm, ECC level) the same incompressible probe payload is embedded
once; every attack is applied to the stego image and extraction is attempted
with the algorithm known (the realistic best case for a recipient). Each cell
reports whether the payload was **recovered and SHA-256 verified**, the error
code otherwise, the raw bit error rate (BER) of the frame bits before error
correction, and how many bytes RS corrected. Nothing is estimated.
"""

from __future__ import annotations

import io
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from typing import Any

import numpy as np
import numpy.typing as npt
from PIL import Image

from . import pipeline
from .codec import ecc as ecc_codec
from .core import container as c
from .core.errors import UmbraError
from .core.registry import get_algorithm, list_algorithms
from .image.io import LoadedImage

Px = npt.NDArray[np.uint8]
Attack = Callable[[Px, np.random.Generator], Px]
PROBE_PASSWORD = "umbra-robustness-probe"  # noqa: S105 - public probe value, not a secret
PROBE_KDF = c.KdfParams(m_kib=8192, t=1, p=1)


def _pil(px: Px) -> Image.Image:
    return Image.fromarray(px[:, :, 0] if px.shape[2] == 1 else px)


def _from_pil(im: Image.Image, channels: int) -> Px:
    a = np.asarray(im.convert("L" if channels == 1 else "RGB"), dtype=np.uint8)
    return a[:, :, None] if channels == 1 else a


def jpeg(quality: int, subsampling: int = -1) -> Attack:
    def f(px: Px, _: np.random.Generator) -> Px:
        buf = io.BytesIO()
        _pil(px).save(buf, format="JPEG", quality=quality, subsampling=subsampling)
        return _from_pil(Image.open(buf), px.shape[2])
    return f


def gaussian(sigma: float) -> Attack:
    def f(px: Px, rng: np.random.Generator) -> Px:
        return np.clip(np.rint(px + rng.normal(0, sigma, px.shape)), 0, 255).astype(np.uint8)
    return f


def impulse(fraction: float) -> Attack:
    def f(px: Px, rng: np.random.Generator) -> Px:
        out = px.copy()
        mask = rng.random(px.shape[:2]) < fraction
        out[mask] = rng.choice(np.array([0, 255], dtype=np.uint8), size=(int(mask.sum()), 1))
        return out
    return f


def brightness(delta: int) -> Attack:
    def f(px: Px, _: np.random.Generator) -> Px:
        return np.clip(px.astype(np.int16) + delta, 0, 255).astype(np.uint8)
    return f


def rescale(factor: float) -> Attack:
    def f(px: Px, _: np.random.Generator) -> Px:
        h, w = px.shape[:2]
        im = _pil(px).resize((max(1, round(w * factor)), max(1, round(h * factor))),
                             Image.Resampling.BILINEAR).resize((w, h), Image.Resampling.BILINEAR)
        return _from_pil(im, px.shape[2])
    return f


def crop(pixels: int) -> Attack:
    def f(px: Px, _: np.random.Generator) -> Px:
        return px[pixels:, pixels:].copy()
    return f


# Ordered from mild to destructive; keys are stable API identifiers.
ATTACKS: dict[str, tuple[str, Attack]] = {
    "none": ("No processing (lossless copy)", lambda px, _: px.copy()),
    "jpeg95": ("JPEG quality 95, 4:4:4", jpeg(95, 0)),
    "jpeg90": ("JPEG quality 90", jpeg(90)),
    "jpeg75": ("JPEG quality 75", jpeg(75)),
    "noise1": ("Gaussian noise σ = 1", gaussian(1.0)),
    "noise2": ("Gaussian noise σ = 2", gaussian(2.0)),
    "impulse": ("Impulse noise on 0.5 % of pixels", impulse(0.005)),
    "brightness": ("Brightness +4", brightness(4)),
    "rescale": ("Downscale to 90 % and back", rescale(0.9)),
    "crop": ("Crop 8 px from the top-left", crop(8)),
}


@dataclass
class Cell:
    attack: str
    recovered: bool
    error_code: str | None = None
    ber: float | None = None  # raw frame BER before ECC (None: positions could not be re-read)
    ecc_corrections: int = 0


@dataclass
class Row:
    algorithm: str
    name: str
    ecc: str
    status: str  # ok | does_not_fit | not_applicable | failed
    frame_bytes: int | None = None
    psnr_db: float | None = None
    cells: list[Cell] = field(default_factory=list)
    error_code: str | None = None


@dataclass
class RobustnessReport:
    payload_bytes: int
    attacks: dict[str, str]
    rows: list[Row]
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def robustness_matrix(
    cover: LoadedImage,
    payload_bytes: int = 256,
    algorithms: list[str] | None = None,
    ecc_levels: tuple[str, ...] = ("none", "high"),
    attacks: list[str] | None = None,
    seed: int = 0,
    progress: Callable[[float], None] | None = None,
) -> RobustnessReport:
    rng = np.random.default_rng(seed)
    probe = pipeline.Payload.from_file(rng.integers(0, 256, payload_bytes, dtype=np.uint8)
                                       .tobytes(), "probe.bin")
    algos = ([get_algorithm(a, "image") for a in algorithms] if algorithms
             else list_algorithms("image"))
    names = attacks or list(ATTACKS)
    unknown = set(names) - set(ATTACKS)
    if unknown:
        from .core.errors import InvalidParameter

        raise InvalidParameter("Unknown attack", attacks=sorted(unknown))
    rows: list[Row] = []
    total = len(algos) * len(ecc_levels)
    for i, algo in enumerate(algos):
        for j, level in enumerate(ecc_levels):
            rows.append(_row(cover, probe, algo.id, level, names, seed))
            if progress:
                progress((i * len(ecc_levels) + j + 1) / total)
    return RobustnessReport(payload_bytes, {k: ATTACKS[k][0] for k in names}, rows,
                            list(cover.warnings))


def _row(cover: LoadedImage, probe: pipeline.Payload, algo_id: str, level: str,
         attacks: list[str], seed: int) -> Row:
    algo = get_algorithm(algo_id, "image")
    nsym = ecc_codec.nsym_for(level)
    row = Row(algo.id, algo.name, level, "ok")
    if nsym and algo.keyed:
        row.status = "not_applicable"
        return row
    password = PROBE_PASSWORD if algo.keyed else None
    try:
        res = pipeline.embed(cover, probe, algo.id, password=password, kdf_params=PROBE_KDF,
                             compress=False, ecc=nsym, with_ssim=False)
    except UmbraError as exc:
        row.status = "does_not_fit" if exc.code == "CAPACITY_EXCEEDED" else "failed"
        row.error_code = exc.code
        return row
    row.frame_bytes = res.frame_bytes
    row.psnr_db = res.quality.psnr_db
    stego: LoadedImage = res.stego
    key = None
    if algo.keyed:  # reference bits are read with the same derived permutation key
        key = _probe_key(stego, algo_id)
    ref = algo.extract_bits(stego.pixels, res.frame_bytes * 8, key)
    for k, name in enumerate(attacks):
        attacked = ATTACKS[name][1](stego.pixels, np.random.default_rng(seed + 1000 + k))
        img = LoadedImage(attacked, None, "PNG", stego.original_mode)
        cell = Cell(name, False)
        if attacked.shape == stego.pixels.shape:
            try:
                got = algo.extract_bits(attacked, res.frame_bytes * 8, key)
                cell.ber = round(float(np.mean(got != ref)), 5)
            except UmbraError:
                # Content-adaptive positions: the attack changed which slots exist.
                cell.ber = None
        try:
            out = pipeline.extract(img, algo.id, password=password)
            cell.recovered = out.data == probe.data and out.integrity_verified
            cell.ecc_corrections = out.ecc_corrections
            if not cell.recovered:
                cell.error_code = "INTEGRITY_MISMATCH"
        except UmbraError as exc:
            cell.error_code = exc.code
        row.cells.append(cell)
    return row


def _probe_key(stego: LoadedImage, algo_id: str) -> bytes | None:
    """Recover the keyed permutation from the marked header with the probe password."""
    from .crypto.kdf import derive_master_key
    from .crypto.keys import derive_keys

    algo = get_algorithm(algo_id, "image")
    pre = bytes(np.packbits(algo.extract_bits(stego.pixels, c.preamble_length(True) * 8, None)))
    header, _ = c.parse_preamble(pre, c.DecoderLimits())
    assert header.salt is not None and header.kdf is not None
    return derive_keys(derive_master_key(PROBE_PASSWORD, header.salt, header.kdf)).perm


__all__ = ["ATTACKS", "RobustnessReport", "robustness_matrix"]
