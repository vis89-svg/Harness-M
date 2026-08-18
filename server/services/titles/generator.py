"""Conversation title generation using AI after initial messages."""

import json
from typing import Optional, Dict, Any


class TitleGenerator:
    """Generates conversation titles using AI after initial messages."""
    
    def __init__(self, ai_service):
        self.ai_service = ai_service
    
    def generate_title(self, messages, model=None) -> str:
        """
        Generate a concise conversation title from the first few messages.
        
        Args:
            messages: List of message dicts [{"role": "user", "content": "..."}, ...]
            model: Optional model override
        
        Returns:
            Title string (max 100 characters)
        """
        if not messages or len(messages) < 1:
            return "New Chat"
        
        # Use the first user message as the basis for the title
        # Filter to user messages only
        user_messages = [m for m in messages if m.get("role") == "user"]
        
        if not user_messages:
            return "New Chat"
        
        # Get the first substantive user message
        first_message = user_messages[0].get("content", "")
        
        if not first_message:
            return "New Chat"
        
        # Truncate if too long
        if len(first_message) > 120:
            first_message = first_message[:117] + "..."
        
        # Use AI to generate a proper title if we have enough messages
        if len(user_messages) >= 2:
            return self._ai_generate_title(messages)
        else:
            # Use a simplified version of the first message
            return self._simplify_title(first_message)
    
    def _ai_generate_title(self, messages) -> str:
        """Use AI to generate a concise title."""
        user_messages = [m for m in messages if m.get("role") == "user"]
        
        # Build a prompt for title generation
        system_prompt = """You are generating a short conversation title (max 80 characters).
        Given the conversation below, create a concise title that captures the main topic.
        Output ONLY the title, no other text.
        
        Example titles:
        - "Building a Groq Chatbot"
        - "Django Authentication Help"
        - "Python Coding Questions"
        - "Supabase Storage Issues"
        """
        
        # Build conversation text for AI
        conversation_text = ""
        for msg in messages[:8]:  # First 8 messages
            role = msg.get("role", "")
            content = msg.get("content", "")
            if content:
                conversation_text += f"{role}: {content}\n"
        
        messages_for_ai = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": conversation_text}
        ]
        
        try:
            from ai.models import AIService
            ai_service = AIService()
            response = ai_service.generate(messages_for_ai, model="openai/gpt-oss-20b")
            title = response.get("content", "").strip()
            
            # Clean up the title
            # Remove quotes if present
            title = title.strip('"').strip("'")
            
            # Ensure it's not too long
            if len(title) > 80:
                title = title[:77] + "..."
            
            # Ensure it's not empty
            if not title:
                return "New Chat"
            
            return title
            
        except Exception:
            # Fallback to simplified title
            return self._simplify_title(
                user_messages[0].get("content", "") if user_messages else ""
            )
    
    def _simplify_title(self, first_message: str) -> str:
        """Create a simple title from the first user message."""
        if not first_message:
            return "New Chat"
        
        # Take first ~50 characters
        title = first_message[:50]
        
        # If it's very long, truncate with ellipsis
        if len(title) >= 50:
            title = title[:47] + "..."
        
        # Remove common opening phrases
        phrases = ["how do i", "how to", "i'm working on", "i need help with"]
        lower_title = title.lower()
        for phrase in phrases:
            if lower_title.startswith(phrase):
                title = title[len(phrase):].strip()
                break
        
        # Capitalize first letter
        if title:
            title = title[0].upper() + title[1:]
        
        # Ensure it's not empty
        if not title.strip():
            return "New Chat"
        
        # Truncate to 80 characters max
        if len(title) > 80:
            title = title[:77] + "..."
        
        return title