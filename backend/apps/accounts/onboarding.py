"""Getting-started checklist per role. Every step's "done" state is read from real records
(operations, audit entries, account settings); nothing is ticked on the client's say-so."""

from __future__ import annotations

from typing import Any

from django.db.models import Q
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.models import AuditLogEntry
from apps.common.auth import user_of
from apps.operations.models import EmbedPreset, Operation, OperationKind, OperationStatus

from .models import Role, TwoFactor

EMBEDS = [OperationKind.EMBED, OperationKind.AUDIO_EMBED, OperationKind.VIDEO_EMBED, OperationKind.TEXT_EMBED]
EXTRACTS = [OperationKind.EXTRACT, OperationKind.AUDIO_EXTRACT, OperationKind.VIDEO_EXTRACT,
            OperationKind.TEXT_EXTRACT]


def _ops(user: Any, *kinds: str) -> bool:
    return Operation.objects.filter(user=user, kind__in=kinds, status=OperationStatus.SUCCEEDED).exists()


def _audited(user: Any, action: str, **details: Any) -> bool:
    q = Q(actor=user, action=action, outcome="SUCCESS")
    for k, v in details.items():
        q &= Q(**{f"details__{k}": v})
    return AuditLogEntry.objects.filter(q).exists()


def steps_for(user: Any) -> list[dict[str, Any]]:
    steps: list[dict[str, Any]] = []

    def add(key: str, title: str, text: str, link: str, done: bool) -> None:
        steps.append({"key": key, "title": title, "text": text, "link": link, "done": bool(done)})

    if user.has_role(Role.OPERATOR):
        add("embed",
            "Hide your first message", "Embed an encrypted message in an image, audio, video or text.",
            "/stego/embed", _ops(user, *EMBEDS))
        add("extract", "Recover a hidden payload", "Extract and verify a payload with its password.",
            "/stego/extract", _ops(user, *EXTRACTS))
        add("compare", "Compare algorithms", "See capacity, PSNR/SSIM and detectability side by side.",
            "/stego/compare", _ops(user, OperationKind.COMPARE))
        add("preset", "Save a preset", "Keep your preferred algorithm and protection settings.",
            "/stego/embed", EmbedPreset.objects.filter(user=user).exists())
    if user.has_role(Role.INVESTIGATOR):
        add("analyse",
            "Analyse a suspect file", "Run chi-square, RS and SPA steganalysis on an image or WAV.",
            "/analysis", _ops(user, OperationKind.ANALYZE_IMAGE, OperationKind.ANALYZE_AUDIO))
        add("batch", "Screen a batch", "Triage many files at once, ranked by verdict.", "/analysis/batch",
            _ops(user, OperationKind.BATCH_SCAN))
        add("case", "Open a case", "Group evidence, findings and reports under one case number.", "/cases",
            _audited(user, "case.create"))
        add("evidence", "Register evidence", "Fix a file's SHA-256 and start its chain of custody.", "/cases",
            _audited(user, "evidence.register"))
        add("report", "Generate a report", "Produce a hash-anchored PDF/JSON report for a case.", "/cases",
            _ops(user, OperationKind.REPORT_RENDER))
    if user.has_role(Role.AUDITOR, Role.ADMIN):
        add("verify-audit", "Verify the audit chain", "Check that no audit entry was altered or removed.",
            "/audit", _audited(user, "audit.verify"))
        add("export-audit",
            "Export the audit log", "Download the log as CSV with both chain hashes.", "/audit",
            _audited(user, "export.csv", kind="audit"))
    if user.has_role(Role.ADMIN):
        add("users", "Create a user", "Give a colleague an account and the roles they need.", "/settings",
            _audited(user, "admin.user.create"))
    add("2fa", "Turn on two-factor sign-in", "Protect your account with an authenticator app.", "/account",
        TwoFactor.objects.filter(user=user, confirmed_at__isnull=False).exists())
    return steps


class OnboardingView(APIView):
    def get(self, request: Request) -> Response:
        steps = steps_for(user_of(request))
        return Response({"steps": steps, "done": sum(s["done"] for s in steps), "total": len(steps)})
