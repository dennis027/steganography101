from rest_framework import serializers

from .models import AuditLogEntry


class AuditLogEntrySerializer(serializers.ModelSerializer):
    class Meta:
        model = AuditLogEntry
        fields = ["seq", "at", "actor_label", "actor_ip", "action", "object_type", "object_id",
                  "outcome", "details", "request_id", "prev_hash", "entry_hash"]
        read_only_fields = fields
