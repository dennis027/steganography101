from rest_framework import serializers

from .models import StoredFile


class StoredFileSerializer(serializers.ModelSerializer):
    created_by = serializers.CharField(source="created_by.username", read_only=True)

    class Meta:
        model = StoredFile
        fields = ["id", "sha256", "md5", "size_bytes", "detected_mime", "client_filename",
                  "media_kind", "media_props", "role", "parent", "created_by", "created_at",
                  "retention_until", "purged_at"]
        read_only_fields = fields
