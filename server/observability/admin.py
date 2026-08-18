from django.contrib import admin
from .models import UsageRecord


@admin.register(UsageRecord)
class UsageRecordAdmin(admin.ModelAdmin):
    list_display = (
        "timestamp",
        "provider",
        "model",
        "input_tokens",
        "output_tokens",
        "latency_ms",
        "error_type",
        "used_fallback",
    )
    list_filter = ("provider", "model", "error_type", "used_fallback")
    search_fields = ("provider", "model", "error_message")
    readonly_fields = ("timestamp",)