"""Forensic toolkit and text steganography endpoints.

The forensic tools are stateless: uploads are processed in memory, nothing is stored, and each
use is audited with the file's SHA-256. Carved data is served as an inert attachment and is never
interpreted. Text steganography is recorded as an operation like every other embed and extract.
"""

from __future__ import annotations

import base64
import hashlib
from typing import Any

from django.conf import settings
from django.http import HttpResponse
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.debug import sensitive_post_parameters
from rest_framework import serializers
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.audit import services as audit
from apps.common.auth import user_of
from apps.common.errors import ApiProblem, engine_problem
from apps.common.permissions import IsOperator, IsOperatorOrInvestigator
from apps.media_store.services import read_upload
from apps.operations.models import Operation, OperationKind, OperationStatus
from umbra.core.errors import UmbraError
from umbra.core.types import ContentType
from umbra.forensics import jpeg, profile, spectrum, toolkit

MAX_TEXT_MESSAGE = 16 * 1024


def _b64png(data: bytes) -> str:
    return "data:image/png;base64," + base64.b64encode(data).decode()


def _upload(request: Request, field: str = "file") -> tuple[bytes, str]:
    up = request.FILES.get(field)
    data = read_upload(up, settings.UMBRA_MAX_IMAGE_BYTES, field)
    return data, (getattr(up, "name", "") or "")[:120]


def _audit(request: Request, tool: str, data: bytes, filename: str, **extra: Any) -> None:
    audit.record(f"tools.{tool}", request=request, object_type="tool",
                 details={"sha256": hashlib.sha256(data).hexdigest(), "filename": filename, **extra})


def _inert(data: bytes, name: str, content_type: str = "application/octet-stream") -> HttpResponse:
    from urllib.parse import quote

    resp = HttpResponse(data, content_type=content_type)
    safe = name.encode("ascii", "replace").decode().replace('"', "_").replace("?", "_")
    resp["Content-Disposition"] = f'attachment; filename="{safe}"; filename*=UTF-8\'\'{quote(name)}'
    resp["X-Content-Type-Options"] = "nosniff"
    resp["Content-Security-Policy"] = "default-src 'none'; sandbox"
    resp["Cache-Control"] = "private, no-store"
    resp["X-Umbra-SHA256"] = hashlib.sha256(data).hexdigest()
    return resp


class ToolView(APIView):
    permission_classes = [IsOperatorOrInvestigator]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "analysis"


class MetadataView(ToolView):
    def post(self, request: Request) -> Response:
        data, name = _upload(request)
        try:
            out = toolkit.metadata(data)
        except UmbraError as exc:
            raise engine_problem(exc) from None
        _audit(request, "metadata", data, name, count=len(out["exif"]))
        return Response(out)


class ScrubView(ToolView):
    def post(self, request: Request) -> HttpResponse:
        data, name = _upload(request)
        try:
            clean, fmt, removed = toolkit.scrub(data)
        except UmbraError as exc:
            raise engine_problem(exc) from None
        _audit(request, "scrub", data, name, count=len(removed))
        stem = name.rsplit(".", 1)[0] or "image"
        ext = {"PNG": "png", "JPEG": "jpg"}[fmt]
        resp = _inert(clean, f"{stem}-clean.{ext}", "image/png" if fmt == "PNG" else "image/jpeg")
        resp["X-Umbra-Removed"] = "; ".join(removed)[:2000].encode("ascii", "replace").decode()
        resp["Access-Control-Expose-Headers"] = "X-Umbra-Removed, X-Umbra-SHA256"
        return resp


class ElaView(ToolView):
    def post(self, request: Request) -> Response:
        data, name = _upload(request)
        try:
            quality = int(request.POST.get("quality", 90))
        except (TypeError, ValueError):
            raise ApiProblem("VALIDATION_ERROR", "Request validation failed",
                             errors={"quality": ["Must be a number."]}) from None
        try:
            r = toolkit.ela(data, quality)
        except UmbraError as exc:
            raise engine_problem(exc) from None
        _audit(request, "ela", data, name)
        return Response({**{k: v for k, v in r.items() if k != "png"}, "image": _b64png(r["png"])})


class BitPlaneView(ToolView):
    def post(self, request: Request) -> Response:
        data, name = _upload(request)
        try:
            r = toolkit.bit_plane(data, str(request.POST.get("channel", "R")),
                                  int(request.POST.get("bit", 0)))
        except (TypeError, ValueError):
            raise ApiProblem("VALIDATION_ERROR", "Request validation failed",
                             errors={"bit": ["Must be 0–7."]}) from None
        except UmbraError as exc:
            raise engine_problem(exc) from None
        _audit(request, "bitplane", data, name)
        return Response({**{k: v for k, v in r.items() if k != "png"}, "image": _b64png(r["png"])})


class HiddenDataView(ToolView):
    def post(self, request: Request) -> Response:
        data, name = _upload(request)
        r = toolkit.scan_hidden(data)
        _audit(request, "hidden_scan", data, name, count=len(r["findings"]))
        return Response(r)


class CarveView(ToolView):
    def post(self, request: Request) -> HttpResponse:
        data, name = _upload(request)
        try:
            offset, length = int(request.POST.get("offset", -1)), int(request.POST.get("length", 0))
            part = toolkit.carve(data, offset, length)
        except (TypeError, ValueError):
            raise ApiProblem("VALIDATION_ERROR", "Request validation failed",
                             errors={"offset": ["Offset and length must be numbers."]}) from None
        except UmbraError as exc:
            raise engine_problem(exc) from None
        _audit(request, "carve", data, name, count=length)
        return _inert(part, f"carved-{offset:08x}.bin")


class DiffView(ToolView):
    def post(self, request: Request) -> Response:
        a, an = _upload(request, "a")
        b, bn = _upload(request, "b")
        try:
            r = toolkit.image_diff(a, b)
        except UmbraError as exc:
            raise engine_problem(exc) from None
        _audit(request, "diff", a, an, path=hashlib.sha256(b).hexdigest()[:16])
        return Response({**{k: v for k, v in r.items() if k not in ("png", "mask_png")},
                         "image": _b64png(r["png"]), "mask": _b64png(r["mask_png"])})


class ProfileView(ToolView):
    """Content type, extension mismatch, entropy map and strings for any file."""

    def post(self, request: Request) -> Response:
        data, name = _upload(request)
        r = profile.file_profile(data, name)
        r["sha256"] = hashlib.sha256(data).hexdigest()
        if user_of(request).has_role("INVESTIGATOR", "ADMIN"):  # hash-set names are case data
            from apps.hashsets.services import lookup

            r["hashset_matches"] = lookup([r["sha256"]]).get(r["sha256"], [])
        _audit(request, "profile", data, name, kind=r["type"]["mime"][:60],
               count=r["strings"]["total"])
        return Response(r)


class JpegView(ToolView):
    def post(self, request: Request) -> Response:
        data, name = _upload(request)
        try:
            r = jpeg.analyse_jpeg(data)
        except UmbraError as exc:
            raise engine_problem(exc) from None
        _audit(request, "jpeg", data, name)
        return Response(r)


class SpectrogramView(ToolView):
    def post(self, request: Request) -> Response:
        up = request.FILES.get("file")
        data = read_upload(up, settings.UMBRA_MAX_SYNC_AUDIO_BYTES, "file")
        name = (getattr(up, "name", "") or "")[:120]
        try:
            fft = int(request.POST.get("fft_size", 1024))
        except (TypeError, ValueError):
            raise ApiProblem("VALIDATION_ERROR", "Request validation failed",
                             errors={"fft_size": ["Must be 256, 512, 1024 or 2048."]}) from None
        try:
            r = spectrum.spectrogram(data, fft, max_frames=settings.UMBRA_MAX_SYNC_AUDIO_FRAMES)
        except UmbraError as exc:
            raise engine_problem(exc) from None
        _audit(request, "spectrogram", data, name, frames=r["frames"])
        return Response({**{k: v for k, v in r.items() if k != "image"},
                         "image": _b64png(r["image"])})


# ---- Text steganography --------------------------------------------------------------------

class TextEmbedSerializer(serializers.Serializer):
    cover = serializers.CharField(max_length=200_000, trim_whitespace=False)
    message = serializers.CharField(max_length=MAX_TEXT_MESSAGE, trim_whitespace=False)
    password = serializers.CharField(required=False, allow_blank=True, max_length=1024,
                                     trim_whitespace=False, write_only=True)


class TextExtractSerializer(serializers.Serializer):
    text = serializers.CharField(max_length=400_000, trim_whitespace=False)
    password = serializers.CharField(required=False, allow_blank=True, max_length=1024,
                                     trim_whitespace=False, write_only=True)


def _op(request: Request, kind: str, encrypted: bool) -> Operation:
    now = timezone.now()
    return Operation.objects.create(user=user_of(request), kind=kind, algorithm_id="text.zerowidth.v1",
                                    encrypted=encrypted, status=OperationStatus.RUNNING,
                                    started_at=now)


def _fail(op: Operation, exc: UmbraError) -> None:
    op.status, op.error_code, op.finished_at = OperationStatus.FAILED, exc.code, timezone.now()
    op.error_message = exc.message[:300]
    op.save()


@method_decorator(sensitive_post_parameters("password"), name="dispatch")
class TextEmbedView(APIView):
    permission_classes = [IsOperator]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "stego"

    def post(self, request: Request) -> Response:
        from umbra import pipeline
        from umbra.text.io import cover_text, save_text

        ser = TextEmbedSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        v = ser.validated_data
        password = v.get("password") or None
        op = _op(request, OperationKind.TEXT_EMBED, bool(password))
        payload = pipeline.Payload.from_text(v["message"])
        try:
            res = pipeline.embed(cover_text(v["cover"]), payload, "text.zerowidth.v1",
                                 password=password)
        except UmbraError as exc:
            _fail(op, exc)
            raise engine_problem(exc) from None
        stego = save_text(res.stego)
        digest = hashlib.sha256(payload.data).hexdigest()
        op.status, op.finished_at, op.progress = OperationStatus.SUCCEEDED, timezone.now(), 100
        op.result_summary = {"payload_sha256": digest, "payload_bytes": len(payload.data),
                             "hidden_chars": res.quality.hidden_chars,
                             "visible_chars": len(res.stego.text)}
        op.save()
        audit.record("stego.text.embed", request=request, object_type="operation", object_id=op.id,
                     details={"algorithm": "text.zerowidth.v1", "encrypted": bool(password),
                              "payload_sha256": digest, "payload_bytes": len(payload.data)})
        return Response({"operation_id": str(op.id), "stego_text": stego,
                         "hidden_chars": res.quality.hidden_chars, "encrypted": bool(password),
                         "payload_bytes": len(payload.data), "payload_sha256": digest,
                         "visible_chars": len(res.stego.text)})


@method_decorator(sensitive_post_parameters("password"), name="dispatch")
class TextExtractView(APIView):
    permission_classes = [IsOperatorOrInvestigator]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "stego"

    def post(self, request: Request) -> Response:
        from umbra import pipeline
        from umbra.text.io import load_text

        ser = TextExtractSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        v = ser.validated_data
        password = v.get("password") or None
        op = _op(request, OperationKind.TEXT_EXTRACT, bool(password))
        try:
            out = pipeline.extract(load_text(v["text"]), password=password)
        except UmbraError as exc:
            _fail(op, exc)
            audit.record("stego.text.extract", request=request, outcome="FAILURE",
                         object_type="operation", object_id=op.id,
                         details={"error_code": exc.code})
            raise engine_problem(exc) from None
        op.status, op.finished_at, op.progress = OperationStatus.SUCCEEDED, timezone.now(), 100
        op.encrypted = out.encrypted
        op.result_summary = {"payload_sha256": out.sha256, "payload_bytes": len(out.data)}
        op.save()
        audit.record("stego.text.extract", request=request, object_type="operation",
                     object_id=op.id, details={"payload_sha256": out.sha256,
                                               "encrypted": out.encrypted})
        is_text = out.content_type == ContentType.TEXT
        return Response({"operation_id": str(op.id), "message": out.text if is_text else None,
                         "is_text": is_text, "encrypted": out.encrypted,
                         "integrity_verified": out.integrity_verified,
                         "payload_sha256": out.sha256, "payload_bytes": len(out.data)})
