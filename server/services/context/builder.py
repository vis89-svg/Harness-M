class ContextBuilder:
    """Builds the context sent to the AI model by combining various sources."""
    
    def __init__(self, ai_service, conversation, user, recent_message_count=10):
        self.ai_service = ai_service
        self.conversation = conversation
        self.user = user
        self.recent_message_count = recent_message_count
    
    def build(self, include_summary=True, include_memories=True, 
              include_history=True, max_history_messages=20):
        """
        Build the complete context for the AI model.
        
        Returns a list of message dicts in the format:
        [{"role": "system", "content": "..."}, {"role": "user", "content": "..."}, ...]
        """
        context = []
        
        # 1. System instructions
        context.append({
            "role": "system",
            "content": self._get_system_instructions()
        })
        
        # 2. Conversation summary (if enabled and available)
        if include_summary:
            summary = self._get_conversation_summary()
            if summary:
                context.append({
                    "role": "system",
                    "content": f"Conversation summary: {summary}"
                })
        
        # 3. Recent messages
        recent_messages = self._get_recent_messages(
            count=self.recent_message_count
        )
        context.extend(recent_messages)
        
        # 4. Relevant memories (if enabled)
        if include_memories:
            memories = self._get_relevant_memories()
            for memory in memories:
                context.append({
                    "role": "system",
                    "content": f"Memory: {memory}"
                })
        
        # 5. Retrieved historical messages (if enabled)
        if include_history:
            historical = self._get_historical_messages(
                count=max_history_messages
            )
            context.extend(historical)
        
        return context
    
    def _get_system_instructions(self):
        """Get system instructions for the AI."""
        return (
            "You are a helpful AI assistant. Keep responses concise and relevant. "
            "Be honest about uncertainty. If you cannot verify that an entity "
            "exists (for example an unusual country, library, API, product, or "
            "person), do not describe it as factual - say you could not verify "
            "it and ask for context. Lack of verification is not proof that "
            "something does not exist. Never invent facts, names, numbers, or "
            "codes to make an answer look plausible."
        )
    
    def _get_conversation_summary(self):
        """Get the conversation summary from Supabase or Django."""
        from chat.models import Message
        
        # Get the most recent messages to create a simple summary
        messages = Message.objects.filter(
            conversation=self.conversation
        ).order_by("-created_at")[:5]
        
        if not messages:
            return ""
        
        # Create a simple summary of topics discussed
        topics = []
        for msg in messages:
            content = msg.content[:50] if len(msg.content) > 50 else msg.content
            topics.append(f"{msg.role}: {content}")
        
        return "; ".join(topics)
    
    def _get_recent_messages(self, count=10):
        """Get the most recent messages from the conversation."""
        from chat.models import Message
        
        messages = list(Message.objects.filter(
            conversation=self.conversation
        ).order_by("-created_at")[:count])
        
        # Restore chronological order
        messages.reverse()
        
        result = []
        for msg in messages:
            result.append({
                "role": msg.role,
                "content": msg.content
            })
        
        return result
    
    def _get_relevant_memories(self):
        """Get relevant memories for the user."""
        # Placeholder - implement memory retrieval later
        return []
    
    def _get_historical_messages(self, count=20):
        """Get historical messages for reference."""
        from chat.models import Message
        
        messages = Message.objects.filter(
            conversation=self.conversation
        ).order_by("created_at")[:count]
        
        result = []
        for msg in messages:
            result.append({
                "role": msg.role,
                "content": msg.content
            })
        
        return result