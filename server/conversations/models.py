from django.db import models
from django.contrib.auth.models import User


class Conversation(models.Model):
    """Model representing a conversation between a user and the AI."""
    
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="conversations")
    title = models.CharField(max_length=200, default="New Chat")
    model = models.CharField(max_length=100, default="groq/llama")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]
        verbose_name = "Conversation"
        verbose_name_plural = "Conversations"

    def __str__(self):
        return self.title

    def last_message(self):
        """Get the most recent message in this conversation."""
        from chat.models import Message
        return self.messages.order_by("-created_at").first()
