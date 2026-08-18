from memory.models import Memory


class MemoryExtractor:
    """Extracts important memories from conversation messages."""
    
    IMPORTANCE_KEYWORDS = {
        "preference": ["prefer", "like", "love", "hate", "favorite", "best", "worst"],
        "fact": ["is", "are", "was", "were", "fact", "true", "actually"],
        "decision": ["decide", "decided", "choice", "option", "selected"],
        "requirement": ["need", "must", "require", "important", "critical"],
        "constraint": ["cannot", "can't", "limit", "restriction", "only", "instead"],
        "question": ["?", "question", "unsure", "wonder", "confused"],
    }
    
    def __init__(self, ai_service):
        self.ai_service = ai_service
    
    def extract_from_conversation(self, conversation):
        """
        Extract memories from a conversation.
        
        Args:
            conversation: Conversation instance
            
        Returns:
            List of Memory instances to create
        """
        from chat.models import Message
        
        messages = Message.objects.filter(
            conversation=conversation
        ).order_by("created_at")
        
        if len(messages) < 2:
            return []
        
        memories = []
        for msg in messages:
            extracted = self._extract_from_message(msg)
            memories.extend(extracted)
        
        # Remove duplicates and low-importance memories
        seen = set()
        filtered_memories = []
        for memory in memories:
            key = (memory.content[:80], memory.type)
            if key not in seen and memory.importance >= 0.3:
                seen.add(key)
                filtered_memories.append(memory)
        
        return filtered_memories
    
    def _extract_from_message(self, message):
        """Extract memories from a single message."""
        memories = []
        content = message.content.lower()
        memory_type = "fact"
        importance = 0.5
        
        # Determine type based on keywords
        for mem_type, keywords in self.IMPORTANCE_KEYWORDS.items():
            if any(keyword in content for keyword in keywords):
                memory_type = mem_type
                break
        
        # Adjust importance based on content characteristics
        if len(message.content) > 100:
            importance += 0.1
        if message.role == "user":
            importance += 0.1
        
        # Cap at 1.0
        importance = min(importance, 1.0)
        
        memories.append(Memory(
            user=message.user,
            content=message.content,
            type=memory_type,
            importance=importance,
        ))
        
        return memories
    
    @staticmethod
    def should_store(message, existing_memories):
        """
        Determine if a message should be stored as memory.
        
        Args:
            message: Message instance
            existing_memories: List of existing Memory instances
            
        Returns:
            Boolean indicating whether to store
        """
        # Don't store system messages
        if message.role == "system":
            return False
        
        # Check against existing memories for duplicates
        content_lower = message.content.lower()
        for mem in existing_memories:
            if mem.content.lower() == content_lower[:100]:
                return False
        
        return True