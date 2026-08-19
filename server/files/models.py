"""File model for user uploads (Phase 2 files tool)."""

from django.db import models
from django.conf import settings


class File(models.Model):
    """A user-uploaded file stored on local disk under MEDIA_ROOT."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="uploaded_files",
    )
    original_name = models.CharField(max_length=255)
    stored_path = models.CharField(max_length=512)
    size = models.BigIntegerField(default=0)
    mime = models.CharField(max_length=128, blank=True, default="")
    ext = models.CharField(max_length=16, blank=True, default="")
    uploaded_at = models.DateTimeField(auto_now_add=True)
    deleted = models.BooleanField(default=False)

    class Meta:
        ordering = ["-uploaded_at"]

    def __str__(self):
        return f"{self.original_name} (user {self.user_id})"