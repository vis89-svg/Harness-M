from django.contrib import admin
from .models import Message


@admin.register(Message)
class MessageAdmin(admin.ModelAdmin):
    list_display = ["id", "conversation", "role", "user", "created_at"]
    list_filter = ["role", "created_at"]
    search_fields = ["content", "user__email"]
    raw_id_fields = ["conversation", "user"]