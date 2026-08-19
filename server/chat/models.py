from django.db import models
from django.contrib.auth.models import User
from conversations.models import Conversation


class Message(models.Model):
    """Model representing a message in a conversation."""
    
    ROLES = [
        ("system", "System"),
        ("user", "User"),
        ("assistant", "Assistant"),
        ("tool", "Tool"),
    ]
    
    conversation = models.ForeignKey(
        Conversation, 
        on_delete=models.CASCADE, 
        related_name="messages"
    )
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    role = models.CharField(max_length=10, choices=ROLES)
    content = models.TextField()
    model = models.CharField(max_length=100, default="groq/llama")
    token_count = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    embedding = models.JSONField(null=True, blank=True, help_text="Vector embedding for semantic search")

    # Structured spreadsheet card (created by the xlsx_create tool)
    table_headers = models.JSONField(null=True, blank=True)
    table_rows = models.JSONField(null=True, blank=True)
    download_url = models.CharField(max_length=512, blank=True, default="")
    # Name of the file attached to this message (if any)
    attached_name = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        ordering = ["created_at"]
        verbose_name = "Message"
        verbose_name_plural = "Messages"

    def __str__(self):
        return f"{self.role}: {self.content[:50]}..."