"""Synchronous image, audio and video steganography services (ADR-003: passwords never leave this process).

Each function receives already-validated request data, calls the engine,
persists secret-free records and returns a JSON-ready dict.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.audit import services as audit
from apps.common.errors import ApiProblem, engine_problem
from apps.media_store import services as media_svc
from apps.media_store.models import FileRole, StoredFile
from umbra import pipeline
from umbra.audio.io import LoadedAudio, load_wav
from umbra.core.errors import UmbraError
from umbra.core.types import ContentType, Profile
from umbra.forensics.filetype import identify
from umbra.image.io import LoadedImage, load_image, save_png
from umbra.media import OUTPUT_EXTENSION, save_media
from umbra.video.io import LoadedVideo, load_video

from ..models import FileUse, Operation, OperationFile, OperationKind, OperationStatus


@dataclass
class CoverUpload:
    data: bytes
    filename: str


_KINDS = {
    "image": (OperationKind.EMBED, OperationKind.EXTRACT),
    "audio": (OperationKind.AUDIO_EMBED, OperationKind.AUDIO_EXTRACT),
    "video": (OperationKind.VIDEO_EMBED, OperationKind.VIDEO_EXTRACT),
}


def _load(data: bytes, media: str = "image") -> LoadedImage | LoadedAudio | LoadedVideo:
    """Decode by the endpoint's media type; a PNG sent to an audio endpoint is rejected (415)."""
    try:
        if media == "video":
            return load_video(data, max_pixel_frames=settings.UMBRA_MAX_SYNC_VIDEO_PIXEL_FRAMES,
                              max_frames=settings.UMBRA_MAX_SYNC_VIDEO_FRAMES)
        if media == "audio":
            return load_wav(data, max_frames=settings.UMBRA_MAX_SYNC_AUDIO_FRAMES)
        return load_image(data, max_pixels=settings.UMBRA_MAX_SYNC_IMAGE_PIXELS)
    except UmbraError as exc:
        raise engine_problem(exc) from None


def _image_props(obj: LoadedImage | LoadedAudio | LoadedVideo) -> dict[str, Any]:
    if isinstance(obj, LoadedVideo):
        return {"media": "video", "width": obj.width, "height": obj.height,
                "frames": obj.n_frames, "fps": obj.fps, "duration_s": round(obj.duration_s, 3),
                "channels": obj.channel_names, "format": "MKV/FFV1",
                "source_codec": obj.source_codec, "source_container": obj.source_container,
                "audio": obj.audio_codecs}
    if isinstance(obj, LoadedAudio):
        return {"media": "audio", "frames": obj.frames, "channels": obj.channel_names,
                "sample_rate": obj.sample_rate, "bits_per_sample": obj.bits_per_sample,
                "duration_s": round(obj.duration_s, 3), "format": "WAV"}
    return {"media": "image", "width": obj.width, "height": obj.height,
            "channels": obj.channel_names, "format": obj.format, "mode": obj.original_mode,
            "has_alpha": obj.alpha is not None}


def _start(kind: str, user: Any, algorithm_id: str = "", params: dict[str, Any] | None = None,
           encrypted: bool = False) -> Operation:
    return Operation.objects.create(kind=kind, user=user, algorithm_id=algorithm_id,
                                    params=params or {}, encrypted=encrypted,
                                    status=OperationStatus.RUNNING, started_at=timezone.now())


def _fail(op: Operation, exc: UmbraError, request: Any, action: str) -> ApiProblem:
    op.status = OperationStatus.FAILED
    op.error_code = exc.code
    op.error_message = exc.message[:300]
    op.finished_at = timezone.now()
    op.save(update_fields=["status", "error_code", "error_message", "finished_at"])
    audit.record(action, request=request, outcome="FAILURE", object_type="operation",
                 object_id=op.id, details={"error_code": exc.code, "algorithm": op.algorithm_id})
    return engine_problem(exc)


def _succeed(op: Operation, summary: dict[str, Any]) -> None:
    op.status = OperationStatus.SUCCEEDED
    op.progress = 100
    op.result_summary = summary
    op.finished_at = timezone.now()
    op.save(update_fields=["status", "progress", "result_summary", "finished_at"])


def capacity(user: Any, cover: CoverUpload, algorithm_id: str, payload_bytes: int | None,
             encrypted: bool, profile: Profile, *, payload_kind: str = "file",
             payload_filename: str = "payload.bin", media: str = "image",
             ecc: str = "none") -> dict[str, Any]:
    img = _load(cover.data, media)
    payload = None
    if payload_bytes is not None:
        if payload_kind == "text":
            payload = pipeline.Payload(ContentType.TEXT, b"")
        else:
            payload = pipeline.Payload.from_file(b"", payload_filename)
    try:
        rep = pipeline.capacity_report(img, algorithm_id, payload, encrypted=encrypted,
                                       profile=profile, stored_payload_bytes=payload_bytes,
                                       ecc=None if ecc == "none" else ecc)
    except UmbraError as exc:
        raise engine_problem(exc) from None
    return {"capacity": rep.to_dict(), "image": _image_props(img)}


def embed(
    request: Any,
    cover: CoverUpload,
    algorithm_id: str,
    *,
    text: str | None,
    payload_data: bytes | None,
    payload_filename: str | None,
    password: str | None,
    profile: Profile,
    compress: bool,
    media: str = "image",
    ecc: str = "none",
) -> dict[str, Any]:
    user = request.user
    img = _load(cover.data, media)
    if text is not None:
        payload = pipeline.Payload.from_text(text)
    else:
        assert payload_data is not None
        payload = pipeline.Payload.from_file(payload_data, payload_filename)
    params = {"profile": profile.value, "compress": compress, "ecc": ecc,
              "content_type": payload.content_type.name}
    op = _start(_KINDS[media][0], user, algorithm_id, params, encrypted=bool(password))
    try:
        detected = pipeline.validate_payload(payload,
                                             max_bytes=settings.UMBRA_MAX_PAYLOAD_BYTES)
        result = pipeline.embed(img, payload, algorithm_id, password=password, profile=profile,
                                compress=compress, ecc=None if ecc == "none" else ecc)
    except UmbraError as exc:
        raise _fail(op, exc, request, "stego.embed") from None
    finally:
        password = None  # noqa: F841 - drop the reference as early as possible

    stego_bytes = save_media(result.stego)
    with transaction.atomic():
        cover_file = media_svc.store(cover.data, role=FileRole.ORIGINAL_UPLOAD, user=user,
                                 client_filename=cover.filename, media_props=_image_props(img))
        stem = (cover.filename.rsplit(".", 1)[0] or "cover")[:100]
        stego_file = media_svc.store(stego_bytes, role=FileRole.STEGO_OUTPUT, user=user,
                                 client_filename=f"{stem}.stego{OUTPUT_EXTENSION[media]}",
                                 parent=cover_file,
                                 media_props=_image_props(result.stego))
        OperationFile.objects.create(operation=op, stored_file=cover_file, use=FileUse.COVER)
        OperationFile.objects.create(operation=op, stored_file=stego_file, use=FileUse.STEGO)
        summary = {
            "capacity": result.capacity.to_dict(),
            "quality": result.quality.to_dict(),
            "frame_bytes": result.frame_bytes,
            "payload_bytes": len(payload.data),
            "payload_sha256": result.payload_sha256,
            "payload_type": detected.mime,
            "compressed": result.compressed,
            "encrypted": result.encrypted,
            "profile": result.profile.value,
            "ecc": ecc,
            "ecc_nsym": result.ecc_nsym,
            "warnings": result.warnings,
            "cover_file_id": str(cover_file.id),
            "stego_file_id": str(stego_file.id),
        }
        _succeed(op, summary)
    audit.record("stego.embed", request=request, object_type="operation", object_id=op.id,
                 details={"algorithm": algorithm_id, "profile": profile.value, "media": media,
                          "ecc": ecc, "encrypted": result.encrypted, "compressed": result.compressed,
                          "content_type": payload.content_type.name,
                          "payload_bytes": len(payload.data),
                          "payload_sha256": result.payload_sha256,
                          "cover_sha256": cover_file.sha256, "stego_sha256": stego_file.sha256})
    return {"operation_id": str(op.id), "algorithm": algorithm_id, **summary,
            "stego_file": {"id": str(stego_file.id), "sha256": stego_file.sha256,
                           "size_bytes": stego_file.size_bytes,
                           "filename": stego_file.client_filename},
            "cover_file": {"id": str(cover_file.id), "sha256": cover_file.sha256}}


def extract(
    request: Any,
    stego: CoverUpload,
    algorithm_id: str | None,
    *,
    password: str | None,
    profile: Profile | None,
    media: str = "image",
) -> dict[str, Any]:
    user = request.user
    img = _load(stego.data, media)
    op = _start(_KINDS[media][1], user, algorithm_id or "",
                {"profile": profile.value if profile else "auto"}, encrypted=bool(password))
    try:
        res = pipeline.extract(img, algorithm_id, password=password, profile=profile,
                               limits=_limits())
    except UmbraError as exc:
        raise _fail(op, exc, request, "stego.extract") from None
    finally:
        password = None  # noqa: F841

    with transaction.atomic():
        stego_file = media_svc.store(stego.data, role=FileRole.ORIGINAL_UPLOAD, user=user,
                                 client_filename=stego.filename, media_props=_image_props(img))
        OperationFile.objects.create(operation=op, stored_file=stego_file, use=FileUse.STEGO)
        out: dict[str, Any] = {
            "operation_id": str(op.id),
            "algorithm": res.algorithm,
            "profile": res.profile.value,
            "content_type": res.content_type.name,
            "encrypted": res.encrypted,
            "compressed": res.compressed,
            "size_bytes": len(res.data),
            "sha256": res.sha256,
            "integrity_verified": res.integrity_verified,
            "container_version": res.container_version,
            "ecc_corrections": res.ecc_corrections,
        }
        summary = dict(out)
        summary.pop("operation_id")
        if res.content_type is ContentType.TEXT:
            out["text"] = res.text
        else:
            ft = identify(res.data)
            payload_file: StoredFile = media_svc.store(
                res.data, role=FileRole.EXTRACTED_PAYLOAD, user=user,
                client_filename=res.filename or "payload.bin", parent=stego_file,
                detected_mime=ft.mime, retention=media_svc.extracted_payload_retention())
            OperationFile.objects.create(operation=op, stored_file=payload_file,
                                         use=FileUse.EXTRACTED)
            file_info = {"id": str(payload_file.id), "filename": payload_file.client_filename,
                         "detected_type": ft.mime, "detected_label": ft.label,
                         "category": ft.category,
                         "declared_mime": res.declared_mime,
                         "expires_at": payload_file.retention_until.isoformat()
                         if payload_file.retention_until else None}
            out["file"] = file_info
            summary["file"] = file_info
        _succeed(op, summary)
    audit.record("stego.extract", request=request, object_type="operation", object_id=op.id,
                 details={"algorithm": res.algorithm, "profile": res.profile.value, "media": media,
                          "encrypted": res.encrypted, "content_type": res.content_type.name,
                          "container_version": res.container_version,
                          "ecc_corrections": res.ecc_corrections,
                          "payload_sha256": res.sha256, "stego_sha256": stego_file.sha256})
    return out


def _limits():  # type: ignore[no-untyped-def]
    from umbra.core.container import DecoderLimits

    return DecoderLimits(max_payload_bytes=settings.UMBRA_MAX_PAYLOAD_BYTES)


# --------------------------------------------------------------------------- comparison
PREVIEW_MAX_SIDE = 320
DIFF_AMPLIFY = 64


def _diff_preview(cover: LoadedImage, stego: LoadedImage) -> str:
    """Amplified |cover − stego| map, max-pooled so sparse changes stay visible, as a data URI."""
    import base64
    import math

    import numpy as np

    from umbra.metrics.image import difference_map

    d = difference_map(cover.pixels, stego.pixels, amplify=DIFF_AMPLIFY)
    f = max(1, math.ceil(max(d.shape) / PREVIEW_MAX_SIDE))
    if f > 1:
        h, w = math.ceil(d.shape[0] / f) * f, math.ceil(d.shape[1] / f) * f
        d = np.pad(d, ((0, h - d.shape[0]), (0, w - d.shape[1])))
        d = d.reshape(h // f, f, w // f, f).max(axis=(1, 3))
    png = save_png(LoadedImage(d[:, :, None].astype(np.uint8), None, "PNG", "L"))
    return "data:image/png;base64," + base64.b64encode(png).decode("ascii")


def compare(
    request: Any,
    cover: CoverUpload,
    algorithm_ids: list[str] | None,
    *,
    text: str | None,
    payload_data: bytes | None,
    payload_filename: str | None,
    password: str | None,
) -> dict[str, Any]:
    from umbra.benchmark import compare_algorithms

    user = request.user
    try:
        img = load_image(cover.data, max_pixels=settings.UMBRA_MAX_COMPARE_IMAGE_PIXELS)
    except UmbraError as exc:
        raise engine_problem(exc) from None
    if text is not None:
        payload = pipeline.Payload.from_text(text)
    else:
        assert payload_data is not None
        payload = pipeline.Payload.from_file(payload_data, payload_filename)
    encrypted = bool(password)
    op = _start(OperationKind.COMPARE, user, "",
                {"algorithms": algorithm_ids or "all",
                 "content_type": payload.content_type.name}, encrypted=encrypted)
    try:
        pipeline.validate_payload(payload, max_bytes=settings.UMBRA_MAX_PAYLOAD_BYTES)
        runs = compare_algorithms(img, payload, algorithm_ids, password=password,
                                  keep_stego=True)
    except UmbraError as exc:
        raise _fail(op, exc, request, "stego.compare") from None
    finally:
        password = None  # noqa: F841

    results = [r.to_dict() for r in runs]
    previews = {r.algorithm: _diff_preview(img, r.stego) for r in runs if r.stego is not None}
    with transaction.atomic():
        cover_file = media_svc.store(cover.data, role=FileRole.ORIGINAL_UPLOAD, user=user,
                                 client_filename=cover.filename, media_props=_image_props(img))
        OperationFile.objects.create(operation=op, stored_file=cover_file, use=FileUse.COVER)
        summary = {"payload_bytes": len(payload.data), "image": _image_props(img),
                   "cover_file_id": str(cover_file.id), "runs": results}
        _succeed(op, summary)
    audit.record("stego.compare", request=request, object_type="operation", object_id=op.id,
                 details={"algorithms": [r.algorithm for r in runs],
                          "encrypted": encrypted,
                          "payload_bytes": len(payload.data), "cover_sha256": cover_file.sha256,
                          "count": sum(1 for r in runs if r.status == "ok")})
    return {"operation_id": str(op.id), **summary, "previews": previews}
