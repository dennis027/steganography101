"""Command-line interface over the engine (FR-CORE-05).

Examples::

    umbra capacity cover.png
    umbra embed cover.png out.png --text "hello"
    umbra embed cover.wav out.wav --file report.pdf --password-prompt
    umbra extract out.png [--out-dir recovered/]

The cover type (PNG/BMP image or PCM WAV) is detected from its content.
"""

from __future__ import annotations

import argparse
import getpass
import json
import sys
from pathlib import Path
from typing import Any

from . import pipeline
from .core.errors import UmbraError
from .core.registry import list_algorithms
from .core.sanitize import sanitize_filename
from .core.types import ContentType, Profile
from .forensics.filetype import identify
from .media import default_algorithm, load_media, save_media


def _load(path: str) -> Any:
    return load_media(Path(path).read_bytes())


def _print(obj: Any) -> None:
    print(json.dumps(obj, indent=2, default=str))


def cmd_algorithms(_: argparse.Namespace) -> int:
    _print([a.info.__dict__ for a in list_algorithms()])  # all media
    return 0


def cmd_capacity(args: argparse.Namespace) -> int:
    img = _load(args.image)
    payload = None
    if args.payload_bytes is not None:
        payload = pipeline.Payload(ContentType.FILE, b"\0" * args.payload_bytes, "x")
    algo = args.algorithm or default_algorithm(img.media)
    _print(pipeline.capacity_report(img, algo, payload).to_dict())
    return 0


def cmd_compare(args: argparse.Namespace) -> int:
    from .benchmark import compare_algorithms

    img = _load(args.cover)
    if (args.text is None) == (args.file is None):
        print("error: exactly one of --text or --file is required", file=sys.stderr)
        return 2
    if args.text is not None:
        payload = pipeline.Payload.from_text(args.text)
    else:
        fp = Path(args.file)
        payload = pipeline.Payload.from_file(fp.read_bytes(), fp.name)
    runs = compare_algorithms(img, payload, args.algorithm or None, password=_password(args),
                              with_ssim=not args.no_ssim)
    _print([r.to_dict() for r in runs])
    return 0


def cmd_analyze(args: argparse.Namespace) -> int:
    from .analysis.report import analyze

    rep = analyze(_load(args.file)).to_dict()
    if not args.full:
        for ch in [rep["overall"], *rep["channels"]]:
            ch.pop("histogram", None)
            ch["chi_square"].pop("curve", None)
    _print(rep)
    return 0


def cmd_classify(args: argparse.Namespace) -> int:
    from .image.io import LoadedImage
    from .ml.model import DEFAULT_MODEL, classify

    obj = _load(args.file)
    if not isinstance(obj, LoadedImage):
        raise SystemExit("ML classification supports images only")
    _print(classify(obj, args.model or DEFAULT_MODEL).to_dict())
    return 0


def cmd_robustness(args: argparse.Namespace) -> int:
    from .image.io import LoadedImage
    from .robustness import robustness_matrix

    img = _load(args.cover)
    if not isinstance(img, LoadedImage):
        raise SystemExit("The robustness matrix supports images only")
    rep = robustness_matrix(img, payload_bytes=args.payload_bytes,
                            algorithms=args.algorithm or None,
                            ecc_levels=tuple(args.ecc), attacks=args.attack or None)
    _print(rep.to_dict())
    return 0


def _password(args: argparse.Namespace) -> str | None:
    """Passwords come from stdin or an interactive prompt, never from argv (visible in ps)."""
    if getattr(args, "password_stdin", False):
        return sys.stdin.readline().rstrip("\n")
    if getattr(args, "password_prompt", False):
        return getpass.getpass("Password: ")
    return None


def cmd_embed(args: argparse.Namespace) -> int:
    img = _load(args.cover)
    if (args.text is None) == (args.file is None):
        print("error: exactly one of --text or --file is required", file=sys.stderr)
        return 2
    if args.text is not None:
        payload = pipeline.Payload.from_text(args.text)
    else:
        p = Path(args.file)
        payload = pipeline.Payload.from_file(p.read_bytes(), p.name)
        pipeline.validate_payload(payload)
    algo = args.algorithm or default_algorithm(img.media)
    result = pipeline.embed(img, payload, algo, **_embed_kwargs(args))
    out = Path(args.output)
    if out.resolve() == Path(args.cover).resolve():
        print("error: output must differ from the cover (originals are preserved)", file=sys.stderr)
        return 2
    out.write_bytes(save_media(result.stego))
    _print({
        "output": str(out),
        "algorithm": result.algorithm,
        "frame_bytes": result.frame_bytes,
        "payload_sha256": result.payload_sha256,
        "encrypted": result.encrypted,
        "compressed": result.compressed,
        "ecc_nsym": result.ecc_nsym,
        "capacity": result.capacity.to_dict(),
        "quality": result.quality.to_dict(),
    })
    return 0


def _embed_kwargs(args: argparse.Namespace) -> dict[str, Any]:
    return {
        "password": _password(args),
        "profile": Profile(args.profile),
        "compress": not args.no_compress,
        "ecc": None if args.ecc == "none" else args.ecc,
    }


def cmd_extract(args: argparse.Namespace) -> int:
    img = _load(args.stego)
    res = pipeline.extract(img, args.algorithm, **_extract_kwargs(args))
    info: dict[str, Any] = {
        "algorithm": res.algorithm,
        "content_type": res.content_type.name,
        "sha256": res.sha256,
        "integrity_verified": res.integrity_verified,
        "encrypted": res.encrypted,
        "size": len(res.data),
    }
    if res.content_type is ContentType.TEXT:
        info["text"] = res.text
    else:
        out_dir = Path(args.out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        target = out_dir / sanitize_filename(res.filename)
        if target.exists():
            target = out_dir / f"{target.stem}.recovered{target.suffix}"
        target.write_bytes(res.data)  # written as data only; never executed
        ft = identify(res.data)
        info["filename"] = res.filename
        info["detected_type"] = ft.mime
        info["written_to"] = str(target)
    _print(info)
    return 0


def _extract_kwargs(args: argparse.Namespace) -> dict[str, Any]:
    return {
        "password": _password(args),
        "profile": Profile(args.profile) if args.profile else None,
    }


def _password_args(s: argparse.ArgumentParser) -> None:
    g = s.add_mutually_exclusive_group()
    g.add_argument("--password-stdin", action="store_true", help="Read password from stdin")
    g.add_argument("--password-prompt", action="store_true", help="Prompt for password")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="umbra", description="Umbra steganography engine CLI")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("algorithms", help="List registered algorithms")
    s.set_defaults(func=cmd_algorithms)

    s = sub.add_parser("capacity", help="Show cover capacity")
    s.add_argument("image")
    s.add_argument("--algorithm", default=None, help="Default depends on the cover type")
    s.add_argument("--payload-bytes", type=int)
    s.set_defaults(func=cmd_capacity)

    s = sub.add_parser("embed", help="Hide text or a file in an image")
    s.add_argument("cover")
    s.add_argument("output")
    s.add_argument("--text")
    s.add_argument("--file")
    s.add_argument("--algorithm", default=None, help="Default depends on the cover type")
    _password_args(s)
    s.add_argument("--profile", choices=["marked", "stealth"], default="marked")
    s.add_argument("--no-compress", action="store_true")
    s.add_argument("--ecc", choices=["none", "low", "medium", "high"], default="none",
                   help="Reed–Solomon error correction (container v2; marked, non-keyed)")
    s.set_defaults(func=cmd_embed)

    s = sub.add_parser("extract", help="Recover a hidden payload")
    s.add_argument("stego")
    s.add_argument("--algorithm", default=None, help="Default: auto-detect (marked profile)")
    s.add_argument("--out-dir", default=".")
    _password_args(s)
    s.add_argument("--profile", choices=["marked", "stealth"], default=None)
    s.set_defaults(func=cmd_extract)

    s = sub.add_parser("analyze", help="Statistical steganalysis of an image or WAV file")
    s.add_argument("file")
    s.add_argument("--full", action="store_true", help="Include histograms and chi-square curves")
    s.set_defaults(func=cmd_analyze)

    s = sub.add_parser("classify", help="ML steganalysis probability for an image")
    s.add_argument("file")
    s.add_argument("--model", help="Model id (default: the shipped model)")
    s.set_defaults(func=cmd_classify)

    s = sub.add_parser("robustness", help="Measure which algorithms survive which processing")
    s.add_argument("cover")
    s.add_argument("--payload-bytes", type=int, default=256)
    s.add_argument("--algorithm", action="append", help="Repeatable; default: all image")
    s.add_argument("--ecc", nargs="+", default=["none", "high"],
                   choices=["none", "low", "medium", "high"])
    s.add_argument("--attack", action="append", help="Repeatable; default: all attacks")
    s.set_defaults(func=cmd_robustness)

    s = sub.add_parser("compare", help="Embed with several algorithms and compare (verified)")
    s.add_argument("cover")
    s.add_argument("--text")
    s.add_argument("--file")
    s.add_argument("--algorithm", action="append", help="Repeat to choose; default: all")
    s.add_argument("--no-ssim", action="store_true")
    _password_args(s)
    s.set_defaults(func=cmd_compare)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.func(args))
    except UmbraError as exc:
        _print({"error": exc.code, "message": exc.message, "details": exc.details})
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
