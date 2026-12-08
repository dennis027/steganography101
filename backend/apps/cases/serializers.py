from __future__ import annotations

from typing import Any

from rest_framework import serializers

from .models import Case, CaseMember, CaseRole, CaseStatus, CustodyEvent, EvidenceItem, Finding


def _user(u: Any) -> dict[str, Any] | None:
    return {"id": str(u.id), "username": u.username, "display_name": u.display_name} if u else None


class CaseSerializer(serializers.ModelSerializer):
    created_by = serializers.SerializerMethodField()
    evidence_count = serializers.SerializerMethodField()
    my_role = serializers.SerializerMethodField()

    class Meta:
        model = Case
        fields = ["id", "case_number", "title", "description", "status", "created_by",
                  "created_at", "closed_at", "evidence_count", "my_role"]
        read_only_fields = fields

    def get_created_by(self, obj: Case) -> dict[str, Any] | None:
        return _user(obj.created_by)

    def get_evidence_count(self, obj: Case) -> int:
        return getattr(obj, "n_evidence", None) or obj.evidence.count()

    def get_my_role(self, obj: Case) -> str | None:
        user = self.context["request"].user
        return next((m.role_in_case for m in obj.members.all() if m.user_id == user.id), None)


class CaseCreateSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=200)
    description = serializers.CharField(max_length=5000, required=False, allow_blank=True,
                                        default="")


class CaseStatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=CaseStatus.choices)


class MemberSerializer(serializers.ModelSerializer):
    user = serializers.SerializerMethodField()
    added_by = serializers.SerializerMethodField()

    class Meta:
        model = CaseMember
        fields = ["user", "role_in_case", "added_by", "added_at"]

    def get_user(self, obj: CaseMember) -> dict[str, Any] | None:
        return _user(obj.user)

    def get_added_by(self, obj: CaseMember) -> dict[str, Any] | None:
        return _user(obj.added_by)


class MemberAddSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=150)
    role_in_case = serializers.ChoiceField(choices=CaseRole.choices)


class EvidenceRegisterSerializer(serializers.Serializer):
    file = serializers.FileField()
    source_description = serializers.CharField(max_length=2000)
    acquired_at = serializers.DateTimeField(required=False, allow_null=True, default=None)


class EvidenceSerializer(serializers.ModelSerializer):
    case_id = serializers.UUIDField(source="case.id", read_only=True)
    case_number = serializers.CharField(source="case.case_number", read_only=True)
    registered_by = serializers.SerializerMethodField()
    file = serializers.SerializerMethodField()
    hashset_matches = serializers.SerializerMethodField()

    class Meta:
        model = EvidenceItem
        fields = ["id", "evidence_number", "case_id", "case_number", "registered_sha256",
                  "source_description", "acquired_at", "registered_by", "registered_at",
                  "last_verified_at", "integrity_status", "file", "hashset_matches"]
        read_only_fields = fields

    def get_hashset_matches(self, obj: EvidenceItem) -> list[dict[str, Any]]:
        from apps.hashsets.services import match_payload

        return [{**match_payload(m.hashset, m.label), "matched_at": m.matched_at}
                for m in obj.hash_matches.all()]

    def get_registered_by(self, obj: EvidenceItem) -> dict[str, Any] | None:
        return _user(obj.registered_by)

    def get_file(self, obj: EvidenceItem) -> dict[str, Any]:
        f = obj.stored_file
        return {"filename": f.client_filename, "size_bytes": f.size_bytes, "md5": f.md5,
                "detected_mime": f.detected_mime, "media_kind": f.media_kind}


class CustodySerializer(serializers.ModelSerializer):
    actor = serializers.SerializerMethodField()

    class Meta:
        model = CustodyEvent
        fields = ["id", "action", "actor", "at", "sha256_at_event", "operation_id", "report_id",
                  "notes"]

    def get_actor(self, obj: CustodyEvent) -> dict[str, Any] | None:
        return _user(obj.actor)


class AnalyzeEvidenceSerializer(serializers.Serializer):
    method = serializers.ChoiceField(choices=["statistical", "ml"])


class FindingSerializer(serializers.ModelSerializer):
    author = serializers.SerializerMethodField()
    evidence_number = serializers.CharField(source="evidence_item.evidence_number", default=None,
                                            read_only=True)
    supersedes_id = serializers.SerializerMethodField()

    class Meta:
        model = Finding
        fields = ["id", "kind", "text", "evidence_item_id", "evidence_number", "operation_id",
                  "author", "created_at", "superseded_by_id", "supersedes_id"]

    def get_author(self, obj: Finding) -> dict[str, Any] | None:
        return _user(obj.author)

    def get_supersedes_id(self, obj: Finding) -> str | None:
        try:
            return str(obj.supersedes.id)
        except Finding.DoesNotExist:
            return None


class FindingCreateSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=["OBSERVED_FACT", "ANALYST_INTERPRETATION",
                                            "AUTOMATED_RESULT"])
    text = serializers.CharField(max_length=5000)
    evidence_id = serializers.UUIDField(required=False, allow_null=True, default=None)
    operation_id = serializers.UUIDField(required=False, allow_null=True, default=None)
    supersedes = serializers.UUIDField(required=False, allow_null=True, default=None)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if attrs["kind"] == "AUTOMATED_RESULT" and not attrs.get("operation_id"):
            raise serializers.ValidationError(
                {"operation_id": ["An automated result must cite the operation that produced it."]})
        return attrs
