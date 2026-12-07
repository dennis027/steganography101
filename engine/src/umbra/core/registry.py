"""Registry of embedding algorithms across all media.

Codes are unique across media because the container header stores only the code.
Image algorithms use codes 1–31, audio 32–63, video 64–95.
"""

from __future__ import annotations

from .algorithm import CarrierAlgorithm
from .errors import InvalidParameter

_ALGORITHMS: dict[str, CarrierAlgorithm] = {}


def register(algo: CarrierAlgorithm) -> None:
    if algo.id in _ALGORITHMS or any(a.code == algo.code for a in _ALGORITHMS.values()):
        raise ValueError(f"duplicate algorithm registration: {algo.id}")
    _ALGORITHMS[algo.id] = algo


def _ensure_loaded() -> None:
    # Importing the packages registers their algorithms.
    from ..audio import algorithms as _audio  # noqa: F401
    from ..image import algorithms as _image  # noqa: F401
    from ..text import algorithms as _text  # noqa: F401
    from ..video import algorithms as _video  # noqa: F401


def get_algorithm(algorithm_id: str, media: str | None = None) -> CarrierAlgorithm:
    _ensure_loaded()
    algo = _ALGORITHMS.get(algorithm_id)
    if algo is None:
        raise InvalidParameter("Unknown algorithm", algorithm=algorithm_id)
    if media is not None and algo.media != media:
        raise InvalidParameter("Algorithm does not apply to this media type",
                               algorithm=algorithm_id, media=media)
    return algo


def get_algorithm_by_code(code: int) -> CarrierAlgorithm | None:
    _ensure_loaded()
    return next((a for a in _ALGORITHMS.values() if a.code == code), None)


def list_algorithms(media: str | None = None) -> list[CarrierAlgorithm]:
    _ensure_loaded()
    return sorted((a for a in _ALGORITHMS.values() if media is None or a.media == media),
                  key=lambda a: a.code)
