from __future__ import annotations

from rest_framework import serializers

from umbra.core.registry import list_algorithms
from umbra.media import default_algorithm

from .models import Operation, OperationFile


def _algorithm_choices() -> list[str]:
    return [a.id for a in list_algorithms()]


def _keyed(algorithm_id: str | None) -> bool:
    return any(a.id == algorithm_id and a.keyed for a in list_algorithms())


class AlgorithmField(serializers.ChoiceField):
    def __init__(self, **kwargs):  # type: ignore[no-untyped-def]
        super().__init__(choices=_algorithm_choices(), **kwargs)


class MediaAlgorithmMixin:
    """Defaults the algorithm by the endpoint's media and rejects one for another media."""

    def _media_algorithm(self, attrs, field: str = "algorithm", required: bool = True):  # type: ignore[no-untyped-def]
        media = self.context.get("media", "image")  # type: ignore[attr-defined]
        algo = attrs.get(field)
        if algo is None:
            if required:
                attrs[field] = default_algorithm(media)
            return attrs
        if not any(a.id == algo and a.media == media for a in list_algorithms()):
            raise serializers.ValidationError({field: f"This algorithm does not apply to {media}."})
        return attrs


def _validate_ecc(attrs):  # type: ignore[no-untyped-def]
    if attrs.get("ecc", "none") == "none":
        return
    if attrs.get("profile") == "stealth":
        raise serializers.ValidationError(
            {"ecc": "Error correction is available with the marked profile only."})
    if _keyed(attrs.get("algorithm")):
        raise serializers.ValidationError(
            {"ecc": "Error correction is not available for keyed algorithms."})


class RobustnessRequestSerializer(serializers.Serializer):
    cover = serializers.FileField()
    payload_bytes = serializers.IntegerField(min_value=16, max_value=4096, default=128)
    algorithms = serializers.ListField(child=AlgorithmField(), required=False, allow_empty=True,
                                       max_length=32)
    ecc_levels = serializers.ListField(
        child=serializers.ChoiceField(choices=["none", "low", "medium", "high"]),
        required=False, max_length=4)
    attacks = serializers.ListField(child=serializers.CharField(max_length=32), required=False,
                                    max_length=32)

    def validate_algorithms(self, value):  # type: ignore[no-untyped-def]
        if any(not a.startswith("image.") for a in value):
            raise serializers.ValidationError("Only image algorithms are supported.")
        if len(set(value)) != len(value):
            raise serializers.ValidationError("Duplicate algorithm.")
        return value

    def validate_attacks(self, value):  # type: ignore[no-untyped-def]
        from umbra.robustness import ATTACKS

        unknown = sorted(set(value) - set(ATTACKS))
        if unknown:
            raise serializers.ValidationError(f"Unknown attack: {', '.join(unknown)}")
        return value


class CapacityRequestSerializer(MediaAlgorithmMixin, serializers.Serializer):
    cover = serializers.FileField()
    algorithm = AlgorithmField(required=False, allow_null=True, default=None)
    payload_bytes = serializers.IntegerField(required=False, min_value=0)
    payload_kind = serializers.ChoiceField(choices=["text", "file"], default="file")
    payload_filename = serializers.CharField(required=False, allow_blank=True, max_length=255)
    encrypted = serializers.BooleanField(default=False)
    profile = serializers.ChoiceField(choices=["marked", "stealth"], default="marked")
    ecc = serializers.ChoiceField(choices=["none", "low", "medium", "high"], default="none")

    def validate(self, attrs):  # type: ignore[no-untyped-def]
        attrs = self._media_algorithm(attrs)
        _validate_ecc(attrs)
        return attrs


class EmbedRequestSerializer(MediaAlgorithmMixin, serializers.Serializer):
    cover = serializers.FileField()
    algorithm = AlgorithmField(required=False, allow_null=True, default=None)
    text = serializers.CharField(required=False, allow_blank=True, trim_whitespace=False,
                                 max_length=1_000_000)
    payload_file = serializers.FileField(required=False)
    password = serializers.CharField(required=False, allow_blank=True, trim_whitespace=False,
                                     max_length=1024, write_only=True)
    profile = serializers.ChoiceField(choices=["marked", "stealth"], default="marked")
    compress = serializers.BooleanField(default=True)
    ecc = serializers.ChoiceField(choices=["none", "low", "medium", "high"], default="none")

    def validate(self, attrs):  # type: ignore[no-untyped-def]
        attrs = self._media_algorithm(attrs)
        has_text = "text" in attrs
        has_file = attrs.get("payload_file") is not None
        if has_text == has_file:
            raise serializers.ValidationError("Provide exactly one of 'text' or 'payload_file'.")
        if attrs["profile"] == "stealth" and not attrs.get("password"):
            raise serializers.ValidationError({"password": "The stealth profile requires a password."})
        if _keyed(attrs["algorithm"]) and not attrs.get("password"):
            raise serializers.ValidationError(
                {"password": "This algorithm derives its embedding positions from a password."})
        _validate_ecc(attrs)
        return attrs


class CompareRequestSerializer(serializers.Serializer):
    cover = serializers.FileField()
    algorithms = serializers.ListField(child=AlgorithmField(), required=False, allow_empty=True,
                                       max_length=32)
    text = serializers.CharField(required=False, allow_blank=True, trim_whitespace=False,
                                 max_length=262_144)
    payload_file = serializers.FileField(required=False)
    password = serializers.CharField(required=False, allow_blank=True, trim_whitespace=False,
                                     max_length=1024, write_only=True)

    def validate(self, attrs):  # type: ignore[no-untyped-def]
        if ("text" in attrs) == (attrs.get("payload_file") is not None):
            raise serializers.ValidationError("Provide exactly one of 'text' or 'payload_file'.")
        algos = attrs.get("algorithms") or []
        if len(set(algos)) != len(algos):
            raise serializers.ValidationError({"algorithms": "Duplicate algorithm."})
        return attrs


class ExtractRequestSerializer(MediaAlgorithmMixin, serializers.Serializer):
    stego = serializers.FileField()
    algorithm = AlgorithmField(required=False, allow_null=True, default=None)
    password = serializers.CharField(required=False, allow_blank=True, trim_whitespace=False,
                                     max_length=1024, write_only=True)
    profile = serializers.ChoiceField(choices=["auto", "marked", "stealth"], default="auto")

    def validate(self, attrs):  # type: ignore[no-untyped-def]
        return self._media_algorithm(attrs, required=False)


class OperationFileSerializer(serializers.ModelSerializer):
    file_id = serializers.UUIDField(source="stored_file.id")
    sha256 = serializers.CharField(source="stored_file.sha256")
    filename = serializers.CharField(source="stored_file.client_filename")
    size_bytes = serializers.IntegerField(source="stored_file.size_bytes")
    detected_mime = serializers.CharField(source="stored_file.detected_mime")

    class Meta:
        model = OperationFile
        fields = ["use", "name", "file_id", "sha256", "filename", "size_bytes", "detected_mime"]


class OperationSerializer(serializers.ModelSerializer):
    user = serializers.CharField(source="user.username", read_only=True)
    files = OperationFileSerializer(many=True, read_only=True)
    duration_ms = serializers.IntegerField(read_only=True)

    class Meta:
        model = Operation
        fields = ["id", "kind", "algorithm_id", "params", "encrypted", "status", "progress",
                  "error_code", "error_message", "result_summary", "user", "created_at",
                  "started_at", "finished_at", "duration_ms", "files"]
        read_only_fields = fields
