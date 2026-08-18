class MemoryService:
    """Service for memory extraction and retrieval."""
    
    def __init__(self):
        from memory.models import Memory
        from django.contrib.auth.models import User
        self.memory_model = Memory
        self.user_model = User
    
    def extract_from_conversation(self, conversation):
        """
        Extract important memories from a conversation.
        
        Args:
            conversation: Conversation instance
            
        Returns:
            List of Memory instances
        """
        from memory.services.extractor import MemoryExtractor
        from ai.models import AIService
        
        ai_service = AIService()
        extractor = MemoryExtractor(ai_service=ai_service)
        memories = extractor.extract_from_conversation(conversation)
        
        # Save memories to database
        saved_memories = []
        for memory in memories:
            # Check if memory already exists
            existing = self.memory_model.objects.filter(
                user=memory.user,
                content=memory.content,
                type=memory.type,
            ).first()
            
            if existing:
                # Update importance if new one is higher
                if memory.importance > existing.importance:
                    existing.importance = memory.importance
                    existing.save()
                saved_memories.append(existing)
            else:
                memory.save()
                saved_memories.append(memory)
        
        return saved_memories
    
    def get_relevant_memories(self, user, user_message, top_k=3):
        """
        Get relevant memories for a user message in a new conversation.
        
        Args:
            user: User instance
            user_message: The current user message text
            top_k: Number of top memories to return
            
        Returns:
            List of Memory instances
        """
        from memory.services.retriever import MemoryRetriever
        
        retriever = MemoryRetriever(
            memory_queryset=self.memory_model.objects.filter(user=user)
        )
        return retriever.get_relevant_memories(user_message, top_k=top_k)
    
    def get_memory_context(self, user, user_message, top_k=3):
        """
        Get memory context formatted for AI inclusion.
        
        Args:
            user: User instance
            user_message: The current user message text
            top_k: Number of top memories to include
            
        Returns:
            List of dicts with role="system" and content="Memory: ..."
        """
        memories = self.get_relevant_memories(user, user_message, top_k=top_k)
        
        if not memories:
            return []
        
        context = []
        for mem in memories:
            context.append({
                "role": "system",
                "content": f"Memory ({mem.get_type_display()}): {mem.content}"
            })
        
        return context