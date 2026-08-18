class MemoryRetriever:
    """Retrieves relevant memories for a new conversation."""
    
    def __init__(self, memory_queryset):
        self.memory_queryset = memory_queryset
    
    def get_relevant_memories(self, user_message, top_k=3):
        """
        Get relevant memories for a user message.
        
        Args:
            user_message: The current user message text
            top_k: Number of top memories to return
            
        Returns:
            List of Memory instances sorted by relevance
        """
        # Simple keyword-based relevance for now
        # In Phase 10, this would use vector embeddings
        user_lower = user_message.lower()
        
        memories = self.memory_queryset.filter(
            user__isnull=False
        )
        
        scored_memories = []
        for mem in memories:
            score = 0.0
            content_lower = mem.content.lower()
            
            # Simple keyword overlap scoring
            user_words = set(user_lower.split())
            mem_words = set(content_lower.split())
            overlap = len(user_words & mem_words)
            
            if overlap > 0:
                score = overlap / len(user_words) if user_words else 0
            
            # Boost by importance
            score *= mem.importance
            
            scored_memories.append((mem, score))
        
        # Sort by score descending and return top_k
        scored_memories.sort(key=lambda x: x[1], reverse=True)
        return [mem for mem, score in scored_memories[:top_k]]