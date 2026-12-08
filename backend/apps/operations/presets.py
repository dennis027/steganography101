"""Saved embedding presets (per user, per media). Settings only: no password, no payload."""

from __future__ import annotations

from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.auth import user_of
from apps.common.errors import ApiProblem
from apps.common.permissions import IsOperator

from .models import EmbedPreset

MAX_PER_MEDIA = 20
MEDIA = ("image", "audio", "video")


class PresetSerializer(serializers.ModelSerializer):
    media = serializers.ChoiceField(choices=MEDIA)
    profile = serializers.ChoiceField(choices=("marked", "stealth"), default="marked")
    ecc = serializers.ChoiceField(choices=("none", "low", "medium", "high"), default="none")
    name = serializers.CharField(max_length=60, trim_whitespace=True)

    class Meta:
        model = EmbedPreset
        fields = ["id", "name", "media", "algorithm_id", "profile", "encrypt", "compress", "ecc",
                  "created_at"]
        read_only_fields = ["id", "created_at"]

    def validate(self, attrs: dict) -> dict:
        from umbra.core.errors import UmbraError
        from umbra.core.registry import get_algorithm

        try:
            get_algorithm(attrs["algorithm_id"], attrs["media"])
        except UmbraError:
            raise serializers.ValidationError(
                {"algorithm_id": ["Unknown algorithm for this media."]}) from None
        return attrs


class PresetsView(APIView):
    permission_classes = [IsOperator]

    def get(self, request: Request) -> Response:
        qs = EmbedPreset.objects.filter(user=user_of(request))
        if request.query_params.get("media") in MEDIA:
            qs = qs.filter(media=request.query_params["media"])
        return Response({"results": PresetSerializer(qs, many=True).data})

    def post(self, request: Request) -> Response:
        ser = PresetSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        user = user_of(request)
        if EmbedPreset.objects.filter(user=user, media=ser.validated_data["media"]).count() >= MAX_PER_MEDIA:
            raise ApiProblem("LIMIT_REACHED", "Too many presets",
                             f"Delete one first (limit {MAX_PER_MEDIA} per media).", 409)
        dup = EmbedPreset.objects.filter(user=user, media=ser.validated_data["media"],
                                         name__iexact=ser.validated_data["name"]).exists()
        try:
            if dup:
                raise IntegrityError
            with transaction.atomic():
                p = ser.save(user=user)
        except IntegrityError:
            raise ApiProblem("VALIDATION_ERROR", "Request validation failed",
                             errors={"name": ["You already have a preset with this name."]}) from None
        return Response(PresetSerializer(p).data, status=status.HTTP_201_CREATED)


class PresetDetailView(APIView):
    permission_classes = [IsOperator]

    def delete(self, request: Request, pk: str) -> Response:
        get_object_or_404(EmbedPreset, pk=pk, user=user_of(request)).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
