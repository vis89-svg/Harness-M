from django.db import models
from django.contrib.auth.models import User
from conversations.models import Conversation


class Memory(models.Model):
    """Model representing important memories that persist across conversations."""
    
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="memories")
    conversation = models.ForeignKey(
        Conversation, 
        on_delete=models.CASCADE, 
        null=True, 
        blank=True, 
        related_name="memories"
    )
    content = models.TextField()
    type = models.CharField(
        max_length=50, 
        choices=[
            ("preference", "Preference"),
            ("fact", "Fact"),
            ("decision", "Decision"),
            ("requirement", "Requirement"),
            ("constraint", "Constraint"),
            ("question", "Unresolved Question"),
        ],
        default="fact"
    )
    importance = models.FloatField(
        default=0.5,
        help_text="Importance score 0.0 (low) to 1.0 (high)"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-importance", "-created_at"]
        verbose_name = "Memory"
        verbose_name_plural = "Memories"

    def __str__(self):
        return f"{self.get_type_display()}: {self.content[:50]}..."