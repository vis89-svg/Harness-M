from rest_framework import serializers
from .models import Message


class MessageSerializer(serializers.ModelSerializer):
    class Meta:
        model = Message
        fields = [
            "id", "conversation", "role", "content",
            "model", "token_count", "created_at",
            "table_headers", "table_rows", "download_url",
            "attached_name",
        ]