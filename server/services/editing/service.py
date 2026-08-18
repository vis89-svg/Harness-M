"""User message editing functionality.

Allows users to edit previous messages and regenerate from that point.
"""

import json
from typing import Optional, Dict, Any, List


class EditingService:
    """Handles editing of previous user messages."""
    
    def __init__(self, ai_service, conversation_service):
        self.ai_service = ai_service
        self.conversation_service = conversation_service
    
    def edit_message(
        self,
        conversation,
        message_id: int,
        new_content: str,
        user_id: int
    ) -> Dict[str, Any]:
        """
        Edit a previous user message and regenerate from that point.
        
        Args:
            conversation: Conversation instance
            message_id: ID of the message to edit
            new_content: New content for the message
            user_id: ID of the user making the edit
        
        Returns:
            dict with edit results and regenerated conversation state
        """
        from chat.models import Message
        from ai.models import AIService
        
        ai_service = AIService()
        
        # Find the message to edit
        try:
            message = Message.objects.get(
                id=message_id,
                conversation=conversation,
                user_id=user_id,
                role="user"
            )
        except Message.DoesNotExist:
            return {
                "success": False,
                "error": "Message not found or access denied",
            }
        
        # Save the original content for reference
        original_content = message.content
        
        # Update the message content
        message.content = new_content
        message.save()
        
        # Get all messages from this point onward
        messages_from_point = Message.objects.filter(
            conversation=conversation,
            created_at__gte=message.created_at
        ).order_by("created_at")
        
        # Build conversation context up to the edited message
        pre_edited_messages = []
        for msg in messages_from_point:
            pre_edited_messages.append({
                "role": msg.role,
                "content": msg.content,
            })
        
        # Rebuild conversation from start up to edited message
        all_messages = Message.objects.filter(
            conversation=conversation
        ).order_by("created_at")
        
        conversation_messages = []
        for msg in all_messages:
            conversation_messages.append({
                "role": msg.role,
                "content": msg.content,
            })
        
        # Regenerate from the edited point
        # Get the user message just before the edit point
        messages_before_edit = Message.objects.filter(
            conversation=conversation,
            created_at__lt=message.created_at
        ).order_by("created_at")
        
        regen_messages = []
        for msg in messages_before_edit:
            regen_messages.append({
                "role": msg.role,
                "content": msg.content,
            })
        
        # Add the edited user message
        regen_messages.append({
            "role": "user",
            "content": new_content,
        })
        
        # Get AI response from the edited point
        try:
            ai_service = AIService()
            response = ai_service.generate(regen_messages)
            
            return {
                "success": True,
                "edited_message_id": message_id,
                "original_content": original_content,
                "new_content": new_content,
                "regenerated_response": response.get("content", ""),
                "model": response.get("model", ""),
                "token_count": response.get("token_count", 0),
            }
            
        except Exception as e:
            return {
                "success": False,
                "error": str(e),
                "edited_message_id": message_id,
                "original_content": original_content,
                "new_content": new_content,
            }
    
    def batch_edit(
        self,
        conversation,
        edits: List[Dict[str, Any]],
        user_id: int
    ) -> Dict[str, Any]:
        """
        Edit multiple messages at once.
        
        Args:
            conversation: Conversation instance
            edits: List of dicts with "message_id" and "new_content"
            user_id: ID of the user making the edits
        
        Returns:
            dict with batch edit results
        """
        results = []
        for edit in edits:
            result = self.edit_message(
                conversation=conversation,
                message_id=edit.get("message_id", 0),
                new_content=edit.get("new_content", ""),
                user_id=user_id
            )
            results.append(result)
        
        # Check if all edits were successful
        all_successful = all(r.get("success", False) for r in results)
        
        return {
            "success": all_successful,
            "results": results,
            "total_edits": len(edits),
            "successful_edits": sum(1 for r in results if r.get("success", False)),
        }