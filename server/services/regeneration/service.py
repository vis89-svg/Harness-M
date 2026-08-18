"""Conversation regeneration functionality.

Allows regenerating an assistant response while keeping the original user message.
Optional: allow using different model, different temperature/settings.
"""

import json
from typing import Optional, Dict, Any, List


class RegenerationService:
    """Handles regeneration of assistant responses."""
    
    def __init__(self, ai_service):
        self.ai_service = ai_service
    
    def regenerate_response(
        self,
        conversation,
        original_user_message: str,
        original_assistant_message: str,
        model=None,
        temperature=None,
        **kwargs
    ) -> Dict[str, Any]:
        """
        Regenerate the assistant response for a conversation.
        
        Args:
            conversation: Conversation instance
            original_user_message: The user message that triggered the original response
            original_assistant_message: The original assistant response to regenerate
            model: Optional model override
            temperature: Optional temperature setting
            **kwargs: Additional arguments for generation
        
        Returns:
            dict with regenerated response and metadata
        """
        from chat.models import Message
        from ai.models import AIService
        
        ai_service = AIService()
        
        # Get all messages in the conversation except the original assistant message
        messages = Message.objects.filter(
            conversation=conversation
        ).order_by("created_at")
        
        # Build conversation context - exclude the original assistant message
        conversation_messages = []
        for msg in messages:
            if msg.content == original_assistant_message and msg.role == "assistant":
                # Skip this message, but keep track that we're regenerating from here
                continue
            conversation_messages.append({
                "role": msg.role,
                "content": msg.content,
            })
        
        # Add the original user message
        conversation_messages.append({
            "role": "user",
            "content": original_user_message,
        })
        
        # Determine model and temperature
        if model is None:
            model = self.ai_service.provider_name or "groq"
        
        if temperature is None:
            # Use default temperature based on task type
            temperature = 0.7
        
        # Build generation kwargs
        generation_kwargs = {}
        if temperature is not None:
            generation_kwargs["temperature"] = temperature
        
        # Add any additional kwargs
        generation_kwargs.update(kwargs)
        
        # Generate new response
        try:
            response = ai_service.generate(conversation_messages, model=model, **generation_kwargs)
            
            return {
                "success": True,
                "regenerated_content": response.get("content", ""),
                "model": response.get("model", model),
                "token_count": response.get("token_count", 0),
                "was_original_model": True,  # Track if same model was used
            }
            
        except Exception as e:
            return {
                "success": False,
                "error": str(e),
                "regenerated_content": original_assistant_message,  # Fall back to original
            }
    
    def regenerate_with_different_model(
        self,
        conversation,
        original_user_message: str,
        original_assistant_message: str,
        new_model: str,
        **kwargs
    ) -> Dict[str, Any]:
        """
        Regenerate the assistant response using a different model.
        
        Args:
            conversation: Conversation instance
            original_user_message: The user message that triggered the original response
            original_assistant_message: The original assistant response to regenerate
            new_model: The model name to use for regeneration
            **kwargs: Additional generation arguments
        
        Returns:
            dict with regenerated response and metadata
        """
        from ai.models import AIService
        
        # Set the new model in the AI service
        ai_service = AIService()
        # The model parameter in generate() will override
        
        result = self.regenerate_response(
            conversation=conversation,
            original_user_message=original_user_message,
            original_assistant_message=original_assistant_message,
            model=new_model,
            **kwargs
        )
        
        result["model_used"] = new_model
        result["was_same_model"] = False
        
        return result
    
    def regenerate_with_different_temperature(
        self,
        conversation,
        original_user_message: str,
        original_assistant_message: str,
        temperature: float,
        **kwargs
    ) -> Dict[str, Any]:
        """
        Regenerate the assistant response with a different temperature.
        
        Args:
            conversation: Conversation instance
            original_user_message: The user message that triggered the original response
            original_assistant_message: The original assistant response to regenerate
            temperature: New temperature value (0.0-1.0)
            **kwargs: Additional generation arguments
        
        Returns:
            dict with regenerated response and metadata
        """
        from ai.models import AIService
        
        ai_service = AIService()
        
        result = self.regenerate_response(
            conversation=conversation,
            original_user_message=original_user_message,
            original_assistant_message=original_assistant_message,
            temperature=temperature,
            **kwargs
        )
        
        result["temperature_used"] = temperature
        result["was_same_temperature"] = False
        
        return result